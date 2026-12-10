#!/usr/bin/env python3
"""Separa um firmware GP-200 / GP-200JR (.bin) nas partes usadas na análise.

Uso: python3 extrair.py FIRMWARE.bin PREFIXO
Gera PREFIXO_mcu.bin (seção 0), PREFIXO_ram.bin (programa principal, carregado em 0x80000000),
PREFIXO_dsp.bin (seção 1), PREFIXO_s2.bin e PREFIXO_s3.bin.

Formato (visto nas versões 1.8.0 da JR e 1.8.2 da GP-200):
  0x00  'FRMW', u32 tamanho - 0x30
  0x0e  u8 soma de verificação = soma dos bytes a partir de 0x30, módulo 256
  0x10  nome do produto ('GP-200' / 'GP-200JR')
  0x30  4 seções: (u32 início no arquivo, u32 tamanho)
  0x58  versão ('V180', 'V182')
  0x60  cabeçalho do programa: u32 0x20028, u32 B, u32 0, u32 B+0x20028, u32 E, u32 0x80000000
  0x78  tabela de vetores (endereço 0 = arquivo 0x78)
  O programa principal (RAM 0x80000000) começa no arquivo em B + 0x78.
"""
import struct, sys, hashlib

def partes(f):
    secoes = [struct.unpack_from('<2I', f, 0x30 + 8 * k) for k in range(4)]
    b = struct.unpack_from('<I', f, 0x64)[0] + 0x78
    ini0, tam0 = secoes[0]
    return secoes, f[b:ini0 + tam0], b

def soma(f):
    return sum(f[0x30:]) & 0xFF

if __name__ == '__main__':
    f = open(sys.argv[1], 'rb').read()
    pre = sys.argv[2]
    print('produto', f[16:32].rstrip(b'\0').decode(), 'versão', f[0x58:0x5c].decode(),
          'soma', f[14], 'calculada', soma(f), 'sha256', hashlib.sha256(f).hexdigest())
    secoes, ram, b = partes(f)
    for k, nome in enumerate(['mcu', 'dsp', 's2', 's3']):
        ini, tam = secoes[k]
        open(f'{pre}_{nome}.bin', 'wb').write(f[ini:ini + tam])
        print(f'seção {k} ({nome}): arquivo {ini:#x}, {tam:#x} bytes')
    open(f'{pre}_ram.bin', 'wb').write(ram)
    print(f'programa principal: arquivo {b:#x} -> RAM 0x80000000, {len(ram):#x} bytes')
