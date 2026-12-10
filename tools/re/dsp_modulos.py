#!/usr/bin/env python3
"""Lista as famílias e os módulos de efeito de uma seção de DSP (PREFIXO_dsp.bin).

Estrutura: base 0x30; base+0x14 = número de famílias; base+0x18 = deslocamentos das tabelas;
cada tabela = u32 quantidade + u32 deslocamento de cada módulo (relativos à base).
"""
import struct, sys
B = 0x30
d = open(sys.argv[1], 'rb').read()
I = lambda o: struct.unpack_from('<I', d, o)[0]
n = I(B + 0x14)
for k in range(n):
    o = I(B + 0x18 + 4 * k)
    cnt = I(B + o)
    mods = [I(B + o + 4 + 4 * i) for i in range(cnt)]
    print(f'família {k}: {cnt} módulos, {mods[0]:#x}..{mods[-1]:#x}')
