#!/usr/bin/env python3
"""Procura, no firmware da JR, os trechos que o Custom 0.8 altera na GP-200.

Uso: python3 mapear_pontos.py gp_original_mcu.bin gp_custom_mcu.bin jr_mcu.bin
Compara original x custom (fora da área grande de código novo), e para cada trecho alterado
procura o mesmo contexto na JR ignorando instruções BL/B.W (que mudam com o deslocamento).
Imprime o endereço provável na JR e a porcentagem de bytes que batem.
"""
import sys, bisect
G = open(sys.argv[1], 'rb').read(); C = open(sys.argv[2], 'rb').read(); J = open(sys.argv[3], 'rb').read()
GRANDE = (0x16c000, 0x25b000)  # área de dados/código novo (offsets na seção 0)
idx = [i for i in range(min(len(G), len(C))) if G[i] != C[i] and not GRANDE[0] <= i < GRANDE[1]]
trechos = []; ini = ant = idx[0]
for i in idx[1:]:
    if i - ant > 16: trechos.append((ini, ant + 1)); ini = i
    ant = i
trechos.append((ini, ant + 1))
def acha(p):
    r = []; s = 0
    while len(r) < 2:
        k = J.find(p, s)
        if k < 0: break
        r.append(k); s = k + 1
    return r
ancoras = []
for a, b in trechos:
    for ctx in (16, 24, 32, 48, 64):
        L = acha(G[a - ctx:a]); R_ = acha(G[b:b + ctx])
        if len(L) == 1: ancoras.append((a, L[0] + ctx - a)); break
        if len(R_) == 1: ancoras.append((a, R_[0] - b)); break
ancoras.sort(); chaves = [x for x, _ in ancoras]
def mascara(a, n):
    m = bytearray(b'\1' * n)
    for i in range(0, n - 3, 2):
        h1 = G[a + i] | G[a + i + 1] << 8; h2 = G[a + i + 2] | G[a + i + 3] << 8
        if (h1 & 0xF800) == 0xF000 and (h2 & 0xC000) == 0xC000: m[i:i + 4] = b'\0\0\0\0'
    return m
for a, b in trechos:
    CTX = 48; ga = a - CTX; n = b - a + 2 * CTX; m = mascara(ga, n)
    k = bisect.bisect(chaves, a); perto = {ancoras[j][1] for j in (k - 1, k) if 0 <= j < len(ancoras)}
    melhor = (0, 1, 0)
    for d0 in perto:
        for d in range(d0 - 0x400, d0 + 0x401, 2):
            ja = ga + d
            if ja < 0 or ja + n > len(J): continue
            s = sum(1 for t in range(n) if m[t] and G[ga + t] == J[ja + t])
            if s > melhor[0]: melhor = (s, sum(m), d)
    s, tot, d = melhor
    print(f'{a:06x} +{b - a:<4} -> {a + d:06x}  {100 * s / tot:.0f}%')
