# Ponte MIDI: M-Vave Chocolate → ESP32-S3 → GP-200JR

Objetivo: controlar a GP-200JR com um M-Vave Chocolate (primeira versão), sem computador e sem fio até o Chocolate.

```
Chocolate ))) BLE MIDI ))) ESP32-S3 ── USB host (OTG) ── GP-200JR
```

> **Alternativa mais simples:** a M-Vave **Chocolate Plus** tem uma porta USB-A marcada "Puerto de host MIDI" (LED HOST no painel), que é a diferença que importa aqui (a v1 também tem entrada de pedal de expressão TRS, e a JR tem pedal de expressão próprio). Com ela, a JR liga direto no controlador, sem ESP32 e sem computador. A ponte abaixo fica como plano B ou para usar dois controladores / traduzir funções. Ao receber a Plus, testar primeiro se o host dela reconhece a JR (dispositivo composto áudio + MIDI).

## Por que precisa de uma ponte

- A GP-200JR não tem MIDI físico: só recebe MIDI pela USB, e como **dispositivo** USB.
- O Chocolate v1 manda MIDI por Bluetooth LE e pela USB-C, também como **dispositivo**.
- Dois dispositivos USB não conversam ligados um no outro. O ESP32-S3 faz os dois papéis que faltam: **central BLE** (ouve o Chocolate) e **host USB** (fala com a JR).

## Configuração na GP-200JR

Global Settings → MIDI (nomes vistos no firmware 1.8.0 da JR):

- **MIDI In Source:** `USB Only`
- **Input Ch (USB):** o canal que a ponte vai usar (ex.: 1)
- **Output Ch (USB) / Clock Out (USB):** não são necessários para a ponte

## Hardware

- Placa ESP32-S3 com a porta USB nativa (OTG) exposta (ex.: ESP32-S3-DevKitC-1, porta marcada "USB", não a "UART").
- **Alimentação:** como host, o ESP precisa entregar 5 V na porta USB (VBUS) para a JR reconhecer a conexão. Muitas placas não ligam o 5 V da entrada à porta OTG. Opções:
  - alimentar a placa pelo pino 5V com uma fonte de 5 V e conferir (multímetro) se o VBUS da porta OTG recebe esses 5 V; ou
  - usar um cabo/adaptador OTG em Y com alimentação.
- A JR continua com a fonte dela; a USB só leva dados (e o VBUS para detecção).
- Cabo: USB-C (ou micro, conforme a placa) OTG → USB da JR.

## Firmware: arquitetura

ESP-IDF 5.x (puro ou via PlatformIO `framework = espidf`), sem componentes gerenciados (nada de `idf_component.yml`), para compilar só com o que vem no ESP-IDF.

Três tarefas:

1. **BLE (NimBLE, papel central)**
   - Procura anúncios com o serviço BLE MIDI `03B80E5A-EDE8-4B33-A751-6CE34EC4C700` (opcional: filtrar também pelo nome anunciado pelo Chocolate, configurável).
   - Conecta, descobre a característica MIDI `7772E5DB-3868-4112-A1A9-F2669D106BF3`, acha o descritor CCCD e escreve `0x0001` para ativar notificações.
   - Se a escrita falhar por autenticação/criptografia insuficiente, chama `ble_gap_security_initiate` e tenta de novo.
   - Ao desconectar, volta a procurar (reconexão automática).
   - Cada notificação vai para o parser BLE MIDI.

2. **USB host**
   - `usb_host_install` + uma tarefa para `usb_host_lib_handle_events` + um cliente (`usb_host_client_register`).
   - Ao conectar um dispositivo: abrir, ler o descritor de configuração e procurar a interface **Audio (0x01) / MIDI Streaming (0x03)**. A JR é composta (áudio + MIDI na mesma porta): reivindicar **só** a interface MIDI (`usb_host_interface_claim`), nunca as de áudio.
   - Guardar o endpoint **bulk OUT** (envio) e o **bulk IN** (leitura). Manter uma leitura contínua no IN só para esvaziar a fila e registrar no log o que a JR responde.
   - Envio: pacotes USB-MIDI de 4 bytes, `[cabo<<4 | CIN, status, dado1, dado2]`, cabo 0. CIN = `status >> 4` para mensagens de canal (0xB = CC, 0xC = PC: `[0x0C, 0xC0|ch, pc, 0]`), CIN 0xF para tempo real de 1 byte.
   - Ao desconectar: liberar a interface, fechar e esperar o próximo dispositivo.

3. **Mapeamento** (entre os dois)
   - Fila FreeRTOS: BLE → mapeamento → USB.
   - Padrão: repassa tudo, regravando o canal para o `Input Ch (USB)` da JR.
   - Tabela de regras editável num único arquivo (`mapa.h` ou similar): mensagem de entrada (tipo + número) → ação de toque curto e ação de toque longo (cada ação = lista de mensagens de saída).
   - Toque longo: configurar o Chocolate para CC momentâneo (127 ao pisar, 0 ao soltar); a ponte mede o tempo até o 0 (limite padrão 600 ms) e dispara a ação curta ou a longa ao soltar.
   - Bancos (opcional, depois): um botão troca a página do mapa e os 4 botões ganham outras funções.

### Parser BLE MIDI (formato da especificação)

Pacote: `cabeçalho` (bit 7 = 1, timestamp alto), depois repetições de `timestamp` (bit 7 = 1) + mensagem MIDI. Regras:

- Byte com bit 7 depois de um timestamp = status; sem status, vale o *running status* da mensagem anterior.
- Bytes de dados (bit 7 = 0) logo após uma mensagem completa, sem timestamp, = nova mensagem com *running status*.
- Tamanho pelos status: 0x8x, 0x9x, 0xAx, 0xBx, 0xEx = 2 dados; 0xCx, 0xDx = 1 dado; 0xF8–0xFF = tempo real (0 dados, não altera o running status).
- SysEx (0xF0 … 0xF7) pode atravessar pacotes: ignorar até o 0xF7 (o 0xF7 vem precedido de um timestamp).

## O que mapear

Os números de CC que a JR aceita (ligar/desligar blocos, tap, tuner, troca de preset/banco) devem vir da tabela de implementação MIDI do manual da Valeton para a GP-200/GP-200JR. **Não chutar números:** preencher o `mapa` a partir do manual e testar um por um.

Ideias para os 4 botões do Chocolate:

| Botão | Curto | Longo |
|---|---|---|
| 1 | Preset anterior (PC) | Tuner |
| 2 | Próximo preset (PC) | Tap tempo |
| 3 | Liga/desliga bloco X (ex.: drive) | Liga/desliga bloco Y |
| 4 | Liga/desliga bloco Z (ex.: delay) | Trocar banco do mapa |

Quando o firmware custom da JR existir, acrescentar CCs para: Scene A–D, juntar/separar as saídas A/B da rota e ligar/desligar o caminho B.

## Mais de um controlador (8 botões)

- O NimBLE do ESP32-S3 aceita várias conexões como central (`CONFIG_BT_NIMBLE_MAX_CONNECTIONS` ≥ 2). A ponte pode conectar dois Chocolates ao mesmo tempo, cada um identificado pelo endereço BLE, com o seu próprio mapa (ex.: controlador 1 = presets e tap, controlador 2 = blocos e scenes).
- Não é preciso ligar um controlador no outro.
- Chocolate Plus: a porta USB-A dela é host MIDI, então ela liga direto na JR sem ponte. Com a ponte, ela também pode entrar como segundo controlador pelo Bluetooth.
- Pedal de expressão: a JR tem o seu, e os Chocolates (v1 e Plus) têm entrada TRS para um pedal extra; a ponte pode repassar o CC desse pedal extra (ex.: volume num pedal, wah no da JR).

## Ordem de montagem e teste

1. **USB host sozinho:** ao ligar a JR, o log deve mostrar VID/PID, a interface MIDI encontrada e os endpoints. Mandar um PC fixo a cada 5 s e ver a JR trocar de preset.
2. **BLE sozinho:** ao ligar o Chocolate, o log deve mostrar a conexão e cada mensagem recebida (ver no app da M-Vave o que cada botão manda).
3. **Juntar:** repassar tudo com o canal regravado.
4. **Mapa:** toque curto/longo e as regras da tabela.
5. **Reconexão:** desligar e religar o Chocolate e a JR em qualquer ordem; a ponte deve se recuperar sozinha.

## Configuração do ESP-IDF (`sdkconfig.defaults`)

- `CONFIG_BT_ENABLED=y`, `CONFIG_BT_NIMBLE_ENABLED=y`, `CONFIG_BT_NIMBLE_ROLE_CENTRAL=y`, `CONFIG_BT_NIMBLE_ROLE_OBSERVER=y` (peripheral/broadcaster podem ficar desligados)
- `CONFIG_USB_HOST_...` usa os padrões; alvo `esp32s3` (`idf.py set-target esp32s3`)
- Log pela UART (porta "UART" da placa), já que a porta USB nativa está ocupada como host: `CONFIG_ESP_CONSOLE_UART_DEFAULT=y`

## Pontos em aberto

- Confirmar se a JR aceita o host do ESP (dispositivo composto, velocidade full-speed) e se precisa de VBUS para enumerar.
- Confirmar se o Chocolate v1 exige pareamento (bond) para liberar as notificações.
- Preencher o mapa com os CCs do manual da Valeton.
