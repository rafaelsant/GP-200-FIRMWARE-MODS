# Port para a GP-200JR e roteamento estilo Quad Cortex — análise

Objetivo: levar os mods do Custom 0.8 (Universal Block, Dual Chain, NAM, Scenes...) para a **GP-200JR** e estender a Dual Chain para ter **dois caminhos com saídas separadas** (ex.: amp 1 só no L e oitavador + amp 2 só no R).

> Nunca gravar na JR um `.bin` feito para a GP-200 (original ou custom). Antes de testar qualquer `.bin` na JR, confirmar o procedimento de recuperação dela (pendente).

Firmwares usados (não ficam no repositório; baixar da Valeton):

| Arquivo | Produto | Versão | SHA-256 |
|---|---|---|---|
| GP-200JR_Firmware_V1.8.0.bin | GP-200JR | V180 | `55c8e34b…4f4bc1` |
| GP-200_USB_Firmware_V1.8.2.bin | GP-200 | V182 | `c3686187…0d23af` |
| blob embutido em `Custom0.8.html` | GP-200 | V182 + mods | — |

Scripts em [`tools/re/`](../tools/re) (Python 3; `pip install capstone` para desmontar).

## Formato do arquivo de firmware

`tools/re/extrair.py` documenta e separa as partes.

- Cabeçalho `FRMW`; byte `0x0e` = soma dos bytes a partir de `0x30`, módulo 256; nome do produto em `0x10`; versão em `0x58`.
- 4 seções descritas em `0x30` (início, tamanho):

| Seção | Conteúdo | JR × GP-200 |
|---|---|---|
| 0 | Processador principal (inclui o cabeçalho do programa) | mesma base de código, deslocada |
| 1 | DSP (catálogo de módulos de efeito) | **iguais, exceto os primeiros 0x2c bytes** (calibração/modelo) |
| 2 | dados (0x48000) | idênticos |
| 3 | dados (0x20000) | diferentes |

## Processador principal

- **NXP i.MX RT (Cortex-M7)**: o init toca os watchdogs em `0x400B8000`, `0x400D0000`, `0x400BC000`.
- Tabela de vetores no endereço 0 = arquivo `0x78`. O reset chama o init (`0x19e7d`) e pula para **`0x80000001`** (SDRAM).
- Cabeçalho em `0x60`: `0x20028, B, 0, B+0x20028, E, 0x80000000`. O programa principal (RAM `0x80000000`) está no arquivo a partir de **`B + 0x78`**:
  - GP-200 1.8.2: `B = 0x22291` → arquivo `0x22309`
  - JR 1.8.0: `B = 0x22c95` → arquivo `0x22d0d`
- Mapeamento confirmado pelos ponteiros de string (26 de 28 strings da Dual Chain batem).

### JR × GP-200

- Amostras de 32 bytes da JR aparecem iguais na GP-200 com deslocamento constante por faixas (ex.: +0x1D48 numa faixa de 768 KB). É a mesma base de código.
- Área de ~1 MB que na GP-200 original guarda um **GIF 480×272** (animação de inicialização) e outros dados: o Custom 0.8 sobrescreveu essa área com o código novo e o banco de NAMs. Na JR essa área existe com conteúdo próprio — verificar o que é antes de reaproveitar.

### Pontos alterados pelo Custom 0.8 (fora da área grande)

148 trechos (`tools/re/mapear_pontos.py`). Procurando na JR com o contexto e ignorando BL/B.W:

| Semelhança | Trechos |
|---|---|
| ≥ 95% | 51 |
| 80–94% | ~48 (provavelmente o mesmo lugar, com endereços de memória diferentes) |
| < 80% | 49 (análise manual; suspeita: footswitches/LEDs, a JR tem menos chaves) |

Os mods de pedal de expressão (0.6.3, 0.7.4) se aplicam: a JR tem pedal de expressão.

## DSP

`tools/re/dsp_modulos.py`. Base `0x30`; 11 famílias com 31, 6, 43, 76, 4, 1, 6, 28, 22, 15 e 1 módulos.

O que o Custom 0.8 muda no DSP é **só o NAM**:
- 35,7 KB anexados no fim: módulo "NAMLit" (parâmetros Input, Output, Volume, Clean; "NAM Lite 48k SRC") + tabelas de coeficientes. Código ARM Thumb com FPU.
- 16 chamadas trocadas por NOP (`bl` → `00bf 00bf`) em 8 módulos idênticos de duas famílias (provavelmente os SnapTone, onde o NAM roda). A chamada removida recebe `r1 = 0x400` (limpeza de um buffer de 1 KB).
- Campo em `0x30` (0x8fa → 0x922) e tamanho em `0x3c` atualizados.
- Nenhum código original do DSP chama o trecho novo.

Como o DSP da JR é igual, **a parte de DSP do NAM deve ser portável direto** (mantendo os 0x2c bytes iniciais da JR).

### Como os efeitos rodam

- Não há chip de DSP separado: o **i.MX RT executa os módulos**. O carregador (`0x3bb0`, código de baixo nível) confere a marca, copia o código para o endereço fixo da família e o resto do módulo para o endereço em `+0x18`, e guarda o módulo em `0x20263384[família]`.
- Chamadas (`0x3e24`, `0x3e44`): `f1 = +0x1C` aplica os parâmetros; `f2 = +0x20` processa `f2(buf, n, params, r3, &ligado, &x, &y)`, com `buf` estéreo intercalado em float, no lugar.
- Endereços de código por família: 0x33200, 0x37200, 0x39200, 0x3e600, 0x66200, 0x68200, 0x6b600, 0x6de00, 0x71e00, 0x74e00, 0x77e00. Estado em endereços fixos da OCRAM (0x2020xxxx).
- Seção 2 = biblioteca de IRs de caixa; seção 3 = presets de fábrica.
- Simulador offline em [`tools/sim/`](../tools/sim): roda os módulos reais no Unicorn e já faz a rota A→L / B→R.

## Dual Chain (processador principal)

A Dual Chain **não tem código de áudio novo**: usa o roteamento que o DSP original já tem (o do FX Loop).

- Código em torno de `0x80230000`–`0x80231100` (RAM, Custom 0.8).
- Strings: `CHAIN`, `Send > `, `Return < `, `CHAIN+FX Series`, `CHAIN+FX Add`, `CHAIN+FX Parallel`, `Pan A`, `Pan B`, `CHAIN Pan`, `BLEND`, `ALIGN`, `Ø B NORMAL/INVERTED`.
- Função de texto da tela em `0x802303dc` (argumento 0 = Send, 1 = Return, 2 = modo):
  - lê a variável de rota em `0x802308dc` (32 bits);
  - `rota == 0` → "CHAIN"; senão, se `rota >> 16 == 0x5847` → "CHAIN+FX Series", senão "CHAIN+FX Parallel";
  - para Send/Return: `(rota >> (8 × arg))` → nibble baixo = posição, bits 2–5 = índice numa tabela de faixas (início/fim) montada por `0x80230360`.
- Ou seja: o ponto onde o sinal **divide** é o "Send" e onde **junta** é o "Return" do FX Loop; os dois já são posições escolhíveis.
- Funções que usam a variável de rota: `0x80230000`, `0x8023006c`, `0x80230204`, `0x802303dc`, `0x802304b8`, `0x80230538`, `0x80230a00`, `0x80230adc`, `0x80230be6`.

## Próximos passos

1. Seguir essas funções até a rotina original que envia a cadeia ao DSP.
2. Entender o que o DSP faz no Return (soma? estéreo?) e se aceita mandar cada caminho para um lado → define se o "sem junção" (A→L, B→R) é só configuração ou precisa de módulo novo no DSP.
3. Achar as funções equivalentes no programa da JR.
4. Teste de ida e volta na JR com um `.bin` que só muda um texto (depois de confirmar a recuperação).

## Proposta de interface

Página **Rota**: knobs = DIVIDE APÓS, B COMEÇA EM, JUNTA EM (bloco ou NENHUM). Página **Saídas** (só com NENHUM): SAÍDA A/B = L, R ou L+R, e nível de B. Com junção, a página 2 continua BLEND/ALIGN/Ø B e a 3 PAN A/PAN B.

![Proposta de tela](rota-proposta.png)
