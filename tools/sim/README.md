# Simulador de áudio (offline)

Executa o código real dos efeitos da GP-200 / GP-200JR num emulador ARM (Unicorn) e passa um WAV por eles. Serve para ouvir rotas novas (ex.: dois caminhos em saídas separadas) antes de gravar qualquer coisa na pedaleira. Não roda em tempo real e não substitui o teste no aparelho.

## Preparar

```sh
pip install unicorn numpy capstone
python3 ../re/extrair.py GP-200JR_Firmware_V1.8.0.bin jr     # gera jr_dsp.bin
```

O firmware vem do site da Valeton e não fica no repositório.

## Usar

```sh
python3 valeton_sim.py jr_dsp.bin lista                         # todos os efeitos e parâmetros
python3 valeton_sim.py jr_dsp.bin processa di.wav out.wav 0:0 2:5:Gain=70 3:3
python3 valeton_sim.py jr_dsp.bin rota di.wav out.wav \
    --pre 0:0 --a 3:3 --b "0:20:Low Oct=80,High Oct=0,Dry=40" "3:14:Gain=55" \
    --saida-a L --saida-b R
python3 teste_basico.py jr_dsp.bin                              # gera um DI sintético e testa 5 efeitos
```

- Efeito = `FAMÍLIA:MÓDULO[:Param=valor,...]`, com os índices de `lista` e os nomes de parâmetro dela.
- Entrada: WAV 16 bits, de preferência 48 kHz (mono vira estéreo). Grave a guitarra direto (DI), sem efeito.
- `rota`: divide depois de `--pre`; cada caminho sai em `L`, `R` ou `LR` (sem juntar). `--nivel-b` em dB.

Exemplos em [`exemplos/`](exemplos): DI sintético (Karplus-Strong) e a rota A→L limpo / B→R oitava + drive.

## Como funciona

Formato dos módulos (detalhes em `docs/gp200jr-analise.md`):

| Campo | Significado |
|---|---|
| `+0x04` | tamanho do módulo |
| `+0x08`, `+0x0C` | início e tamanho do código |
| `+0x10` | descritor: nome, categoria, nº de parâmetros, registros de 0x18 bytes {nome, mín, máx, passo, padrão, índice} |
| `+0x18` | endereço dos dados (o resto do módulo depois do código) |
| `+0x1C` | `f1(params)`: aplica os parâmetros (`params[índice]`, floats nas unidades do painel) |
| `+0x20` | `f2(buf, n, params, r3, &ligado, &x, &y)`: processa `n` amostras estéreo intercaladas (float) no próprio buffer |
| `+0x24` | marca `0xFFAA55AA` |

- O carregador real fica em `0x3bb0` (código de baixo nível): copia o código para o endereço da família e os dados para `+0x18`.
- Cada família tem um endereço fixo de código (0x33200, 0x37200, 0x39200, 0x3e600, 0x66200, 0x68200, 0x6b600, 0x6de00, 0x71e00, 0x74e00, 0x77e00) e estado em endereços fixos da OCRAM (0x2020xxxx). Por isso o simulador usa uma máquina por caminho da rota.
- CPU emulada: modelo "max" do Unicorn (o código usa VSEL/VMAXNM da FPv5 do Cortex-M7).

## Limitações conhecidas

- **Cab (família 5)**: o IR vem da seção 2 por um carregador especial (`0x28ac`); ainda não simulado.
- Tamanho de bloco (32 amostras), `r3` e os dois últimos ponteiros de `f2` são palpites; efeitos com tempo (delay, reverb, mod) ainda não foram conferidos.
- NAM: o módulo do Custom 0.8 está no DSP do Custom; ainda não testado no simulador.
- Sem o roteamento real da pedaleira: a `rota` aqui é a proposta, montada fora do firmware.
