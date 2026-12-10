#!/usr/bin/env python3
"""Simulador offline dos efeitos da GP-200 / GP-200JR.

Executa o código real dos módulos de efeito (seção DSP do firmware) num emulador ARM (Unicorn),
passando um WAV pelos efeitos escolhidos. Não roda em tempo real.

    pip install unicorn numpy
    python3 extrair.py GP-200JR_Firmware_V1.8.0.bin jr      # gera jr_dsp.bin (tools/re)
    python3 valeton_sim.py jr_dsp.bin lista                    # famílias, módulos e parâmetros
    python3 valeton_sim.py jr_dsp.bin processa entrada.wav saida.wav 0:0 3:5:Gain=70,Volume=50
    python3 valeton_sim.py jr_dsp.bin rota entrada.wav saida.wav --pre 0:0 --a 3:0 --b 0:20 3:5 \
        --saida-a L --saida-b R            # divide depois de --pre; A e B saem em L/R/LR, sem juntar

Cada efeito é FAMÍLIA:MÓDULO[:PARAM=VALOR,...] (índices de `lista`).

O que se sabe do formato (ver docs/gp200jr-analise.md):
- módulo: +0x04 tamanho, +0x08 início do código, +0x0C tamanho do código, +0x10 descritor,
  +0x18 endereço dos dados, +0x1C função de parâmetros f1(params), +0x20 função de áudio,
  +0x24 marca 0xFFAA55AA. O carregador (0x3bb0 no código de baixo nível) copia o código para o
  endereço da família e o resto do módulo para +0x18.
- áudio: f2(buf, n, params, r3, &ligado, &x, &y); buf = float estéreo intercalado, no lugar.
- parâmetros: registros de 0x18 bytes {nome, mín, máx, passo, padrão, índice, ...}; params[índice].
"""
import struct, sys, wave
import numpy as np
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UcError, UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import UC_CPU_ARM_MAX
from unicorn.arm_const import *

BASE_CAT = 0x30
FAMILIAS = ['pré/comp', 'wah', 'drive', 'amp', 'ruído', 'cab', 'eq', 'mod', 'delay', 'reverb', 'volume']
RETORNO = 0x00F00000          # endereço de parada (lr)
PILHA = 0x20078000
BUF = 0x83000000
PARAMS = 0x83100000
AUX = 0x83200000              # r3 e ponteiros extras
TAXA = 48000
BLOCO = 32


def u32(d, o):
    return struct.unpack_from('<I', d, o)[0]


def cstr(d, o):
    return d[o:d.find(b'\0', o)].decode('latin-1')


class Catalogo:
    def __init__(self, dsp):
        self.d = d = dsp
        n = u32(d, BASE_CAT + 0x14)
        self.familias = []
        for k in range(n):
            o = u32(d, BASE_CAT + 0x18 + 4 * k)
            cnt = u32(d, BASE_CAT + o)
            self.familias.append([BASE_CAT + u32(d, BASE_CAT + o + 4 + 4 * i) for i in range(cnt)])
        # endereço de carga do código de cada família (alinhado; ver análise)
        self.base_codigo = [min(u32(d, m + 0x1C) for m in ms) - 1 & ~0x1FF for ms in self.familias]

    def modulo(self, fam, idx):
        return Modulo(self, fam, self.familias[fam][idx])


class Modulo:
    def __init__(self, cat, fam, m):
        d = cat.d
        self.fam, self.m = fam, m
        self.tamanho, self.cod_ini, self.cod_tam = u32(d, m + 4), u32(d, m + 8), u32(d, m + 0xC)
        self.dados_end, self.f1, self.f2 = u32(d, m + 0x18), u32(d, m + 0x1C), u32(d, m + 0x20)
        assert u32(d, m + 0x24) == 0xFFAA55AA, 'marca inválida'
        self.codigo = d[m + self.cod_ini:m + self.cod_ini + self.cod_tam]
        self.dados = d[m + self.cod_ini + self.cod_tam:m + self.tamanho]
        self.base = cat.base_codigo[fam]
        desc = m + u32(d, m + 0x10)
        self.nome = cstr(d, m + u32(d, desc + 4))
        self.categoria = cstr(d, m + u32(d, desc + 8))
        n, regs = u32(d, desc + 0x10), m + u32(d, desc + 0x14)
        self.params = []
        for i in range(n):
            r = regs + 0x18 * i
            nome = cstr(d, m + u32(d, r))
            mn, mx, passo, padrao = struct.unpack_from('<4f', d, r + 4)
            self.params.append(dict(nome=nome, min=mn, max=mx, passo=passo, padrao=padrao, indice=d[r + 0x14]))

    def valores(self, ajustes=None):
        v = [0.0] * max([p['indice'] for p in self.params] + [0]) if self.params else []
        v = [0.0] * (max(p['indice'] for p in self.params) + 1) if self.params else [0.0]
        for p in self.params:
            v[p['indice']] = p['padrao']
        for nome, val in (ajustes or {}).items():
            p = next(p for p in self.params if p['nome'].strip().lower() == nome.lower())
            v[p['indice']] = float(val)
        return v


class Maquina:
    """Um processador com memória: TCM, OCRAM e SDRAM como no i.MX RT."""

    def __init__(self):
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.ctl_set_cpu_model(UC_CPU_ARM_MAX)   # VSEL/VMAXNM da FPv5 do Cortex-M7
        for ini, tam in ((0x0, 0x01000000), (0x20000000, 0x00400000), (0x80000000, 0x04000000)):
            mu.mem_map(ini, tam)
        mu.reg_write(UC_ARM_REG_C1_C0_2, mu.reg_read(UC_ARM_REG_C1_C0_2) | (0xF << 20))  # CPACR
        mu.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        mu.mem_write(RETORNO, b'\x00\xbf\x00\xbf')
        self.erros = []
        mu.hook_add(UC_HOOK_MEM_UNMAPPED, self._fora)

    def _fora(self, mu, acesso, end, tam, valor, _):
        self.erros.append(hex(end))
        return False

    def carrega(self, mod):
        self.mu.mem_write(mod.base, mod.codigo)
        if mod.dados_end >= 0x10000:
            self.mu.mem_write(mod.dados_end, mod.dados)

    def chama(self, func, args, pilha=()):
        mu = self.mu
        sp = PILHA - 0x40
        for i, v in enumerate(pilha):
            mu.mem_write(sp + 4 * i, struct.pack('<I', v))
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            mu.reg_write(reg, v)
        mu.reg_write(UC_ARM_REG_SP, sp)
        mu.reg_write(UC_ARM_REG_LR, RETORNO | 1)
        try:
            mu.emu_start(func | 1, RETORNO, count=50_000_000)
        except UcError as e:
            raise RuntimeError(f'falha em {mu.reg_read(UC_ARM_REG_PC):#x}: {e}; acessos fora: {self.erros[-3:]}')


class Efeito:
    def __init__(self, maq, mod, ajustes=None):
        self.maq, self.mod = maq, mod
        maq.carrega(mod)
        self.params = np.array(mod.valores(ajustes), dtype=np.float32)
        self.end_params = PARAMS + 0x100 * mod.fam
        maq.mu.mem_write(self.end_params, self.params.tobytes())
        maq.mu.mem_write(AUX, b'\1' + b'\0' * 0xFF)       # ligado = 1
        maq.chama(mod.f1, [self.end_params])

    def processa(self, bloco):
        mu = self.maq.mu
        n = len(bloco) // 2
        mu.mem_write(BUF, bloco.astype(np.float32).tobytes())
        self.maq.chama(self.mod.f2, [BUF, n, self.end_params, AUX + 0x40], pilha=[AUX, AUX + 0x10, AUX + 0x20])
        return np.frombuffer(bytes(mu.mem_read(BUF, 8 * n)), dtype=np.float32).copy()


def le_wav(caminho):
    with wave.open(caminho) as w:
        assert w.getsampwidth() == 2, 'use WAV 16 bits'
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        if w.getnchannels() == 1:
            x = np.repeat(x, 2)
        if w.getframerate() != TAXA:
            print(f'aviso: {w.getframerate()} Hz; os efeitos esperam {TAXA} Hz')
    return x


def grava_wav(caminho, x):
    y = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(caminho, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(TAXA); w.writeframes(y.tobytes())


def cadeia(cat, especs):
    maq, efeitos = Maquina(), []
    for e in especs:
        partes = e.split(':')
        fam, idx = int(partes[0]), int(partes[1])
        ajustes = dict(kv.split('=') for kv in partes[2].split(',')) if len(partes) > 2 else {}
        efeitos.append(Efeito(maq, cat.modulo(fam, idx), ajustes))
    return efeitos


def mono(y):
    return 0.5 * (y[0::2] + y[1::2])


def rota(cat, x, pre, a, b, saida_a='L', saida_b='R', nivel_b_db=0.0):
    """Divide o sinal depois de `pre` em dois caminhos e manda cada um para L, R ou LR (sem juntar).

    Cada caminho roda numa máquina própria: módulos da mesma família usam endereços fixos."""
    if pre:
        x = processa(cadeia(cat, pre), x)
    ya = processa(cadeia(cat, a), x) if a else x.copy()
    yb = processa(cadeia(cat, b), x) if b else x.copy()
    yb *= 10 ** (nivel_b_db / 20)
    out = np.zeros_like(x)
    for y, destino in ((ya, saida_a), (yb, saida_b)):
        if destino == 'L':
            out[0::2] += mono(y)
        elif destino == 'R':
            out[1::2] += mono(y)
        else:
            out += y
    return out


def processa(efeitos, x):
    y = np.empty_like(x)
    for i in range(0, len(x), 2 * BLOCO):
        b = x[i:i + 2 * BLOCO]
        if len(b) < 2 * BLOCO:
            b = np.pad(b, (0, 2 * BLOCO - len(b)))
        for ef in efeitos:
            b = ef.processa(b)
        y[i:i + 2 * BLOCO] = b[:len(y[i:i + 2 * BLOCO])]
    return y


if __name__ == '__main__':
    cat = Catalogo(open(sys.argv[1], 'rb').read())
    if sys.argv[2] == 'lista':
        for f, ms in enumerate(cat.familias):
            print(f'== {f} {FAMILIAS[f] if f < len(FAMILIAS) else ""} (código em {cat.base_codigo[f]:#x})')
            for i in range(len(ms)):
                mo = cat.modulo(f, i)
                ps = ', '.join(f"{p['nome'].strip()}={p['padrao']:g}" for p in mo.params)
                print(f'  {f}:{i:<3} {mo.nome:<16} [{mo.categoria}] {ps}')
    elif sys.argv[2] == 'processa':
        x = le_wav(sys.argv[3])
        grava_wav(sys.argv[4], processa(cadeia(cat, sys.argv[5:]), x))
    elif sys.argv[2] == 'rota':
        import argparse
        ap = argparse.ArgumentParser(prog='valeton_sim.py DSP rota')
        ap.add_argument('entrada'); ap.add_argument('saida')
        ap.add_argument('--pre', nargs='*', default=[]); ap.add_argument('--a', nargs='*', default=[])
        ap.add_argument('--b', nargs='*', default=[])
        ap.add_argument('--saida-a', default='L', choices=['L', 'R', 'LR'])
        ap.add_argument('--saida-b', default='R', choices=['L', 'R', 'LR'])
        ap.add_argument('--nivel-b', type=float, default=0.0, help='dB')
        g = ap.parse_args(sys.argv[3:])
        grava_wav(g.saida, rota(cat, le_wav(g.entrada), g.pre, g.a, g.b, g.saida_a, g.saida_b, g.nivel_b))
