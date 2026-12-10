#!/usr/bin/env python3
"""Desmonta Thumb-2 do programa principal (PREFIXO_ram.bin, base 0x80000000), mostrando
o valor e a string de cada literal carregado com ldr [pc, #].

Uso: python3 desmontar.py PREFIXO_ram.bin ENDEREÇO_HEX N_INSTRUÇÕES
     python3 desmontar.py PREFIXO_ram.bin refs ENDEREÇO_DO_LITERAL_HEX
Requer: pip install capstone
"""
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB, CS_MODE_MCLASS
import struct, sys
R = open(sys.argv[1], 'rb').read(); BASE = 0x80000000
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
lit = lambda a: struct.unpack_from('<I', R, a - BASE)[0]
def texto(v):
    o = v - BASE
    if 0 <= o < len(R):
        s = R[o:R.find(b'\0', o)]
        if 2 < len(s) < 40 and all(32 <= c < 127 for c in s): return repr(s.decode())
    return ''
def alvo_ldr(i):
    if i.mnemonic.startswith('ldr') and '[pc, #' in i.op_str:
        return ((i.address + 4) & ~3) + int(i.op_str.split('#')[1].rstrip(']'), 16)
def desmontar(a, n):
    for i in list(md.disasm(R[a - BASE:a - BASE + n * 4], a))[:n]:
        t = alvo_ldr(i); ex = f' ; ={lit(t):#x} {texto(lit(t))}' if t else ''
        print(f'  {i.address:08x} {i.mnemonic:<8} {i.op_str}{ex}')
def refs(alvo):
    for st in range(alvo - 0x1000, alvo, 2):
        for i in md.disasm(R[st - BASE:st - BASE + 4], st):
            if alvo_ldr(i) == alvo: print(hex(i.address))
            break
if sys.argv[2] == 'refs': refs(int(sys.argv[3], 16))
else: desmontar(int(sys.argv[2], 16), int(sys.argv[3]))
