# Protocolo BLE do Beeline Moto II

Os valores hexadecimais representam o payload da característica GATT, exceto quando identificados como ATT. A marca [NÃO CONFIRMADO] indica interpretações ou comportamentos sem confirmação.

## GATT e papéis

| Lado servidor | UUID | Função |
| --- | --- | --- |
| Moto II | `c5d70001-c45d-4f12-8693-7ef838e96446` | Serviço de navegação proprietário. |
| Moto II | `c5d70002-c45d-4f12-8693-7ef838e96446` | Escrita Android → Moto II. `WRITE_TYPE_NO_RESPONSE`, ATT Write Command `0x52`. |
| Moto II | `c5d70003-c45d-4f12-8693-7ef838e96446` | Notificação Moto II → Android, ATT `0x1B`. |
| Moto II | `00002902-0000-1000-8000-00805f9b34fb` | CCCD da notificação. O Android grava `01 00`. |
| Android | `00001805-0000-1000-8000-00805f9b34fb` | Current Time Service local. O Moto II é cliente. |
| Android | `00002a2b-0000-1000-8000-00805f9b34fb` | Current Time, leitura e notificação. |
| Android | `00002a0f-0000-1000-8000-00805f9b34fb` | Local Time Information, leitura. |
| Android | `00002902-0000-1000-8000-00805f9b34fb` | CCCD do Current Time, aceita assinatura de notificações. |

Identifique as características pelo UUID. Handles ATT são locais à tabela GATT da sessão (num log de hora, `0x00A6` era o de Current Time). Não os fixe no app.

## Conexão e handshake

1. **Parear o Moto II.** Descubra o dispositivo via BLE. O Android gerencia o vínculo com `BluetoothDevice.createBond()` quando necessário.
2. **Conectar.** Disponibilize o Current Time Service local antes de chamar `connectGatt(autoConnect=false, TRANSPORT_LE)`.
3. Em `STATE_CONNECTED`: `discoverServices()`, obtém serviço, escrita, notificação e CCCD, ativa notificações localmente e grava o descritor.
4. CCCD gravado com sucesso: cliente pronto para enviar comandos. Não há probe obrigatório antes de navegar. O probe manual escreve `04` e aguarda uma notificação iniciada por `05`.
5. **Início de viagem:** `28 00 → 0D 05 06 → 16 00 00 00 00 → 24 00`, depois os quadros. Na reconexão: reinscreve notificações, reabre a tela e restaura quadro e pausa, sem repetir o início de viagem.
6. Uma escrita por vez. `onCharacteristicWrite` libera a fila mesmo com Write Without Response; isso confirma só o processamento local, não o efeito no visor. Registros do minimapa acima de 20 bytes são fragmentados.

Sequência observada no app oficial: `01 → 01 04 03 03 E4`; `04 → 05 4D 00 0F A5`; depois `03`, `02`, respostas `02 00 09 06 02` e `03 63 C1 42 2E`, e escritas `0D 01 01`, `07 07 00`, `28 00`. [NÃO CONFIRMADO] Semântica da sequência do oficial e dos bytes após `05`.

## Relógio

- `2A2B`: dez bytes. Ano uint16 little-endian, mês, dia, hora, minuto, segundo, dia da semana (segunda = 1), fração em 1/256 s e motivo do ajuste. O Android fornece a hora local do telefone.
- `2A0F`: dois bytes. Deslocamento padrão do fuso em quartos de hora (int8) e código do horário de verão. `0x80` = fuso desconhecido; `0xFF` = ajuste de verão desconhecido.
- Exemplo ilustrativo: o Moto II lê `2A2B` e recebe `D0 07 01 01 0C 00 00 06 00 00`, que representa 1º de janeiro de 2000, às 12h, sábado.

## Mensagens de navegação (Android → Moto II)

| Payload | Uso |
| --- | --- |
| `28 00` | Acorda o visor. Enviado ao iniciar, retomar e reconectar, e a cada 120 s durante a rota conectada. |
| `0D 05 06` | Abre a tela de navegação. |
| `16 00 00 00 00` | Inicializa a viagem. O aviso de reconexão foi observado com esta inicialização. |
| `24 00` / `24 02` | Andamento / pausa. Pausa usa antes `1D 06 0A`. Retomada: `28 00 → 24 00 → 1D 05 0A`. |
| `1B 02` / `1B 00` | Mostra / limpa **Recalculando rota**. |
| `08 DD DD DD DD` | Distância em metros até o alvo atual, uint32 big-endian. |
| `0C XX` | Define o nível de bateria do celular exibido no Moto II. `XX` é a porcentagem em um byte (`0x00` a `0x64`). Por exemplo, `0C 4B` indica 75%. Comportamento verificado no Moto II. |
| `12 HH HH 00 01 00 00 MM MM` | Rumo big-endian em graus, 0 = norte, 90 = leste. `02 2C` em movimento, `00 00` parado. [NÃO CONFIRMADO] Unidade de MM e bytes fixos intermediários. |
| `13 SS NN` | Etapa atual zero-based e total incluindo destino. `13 00 01` sem paradas. Habilita pular parada no Moto II quando há etapas intermediárias. |
| `1A PP PP QQ QQ` | Progresso em escala `0000..0FFF`, dois inteiros big-endian. O Waze de teste envia a mesma fração nos dois campos a cada segundo. Por exemplo, `1A 08 00 08 00` representa 50%. `1A FF FF FF FF` limpa o valor quando faltam dados. A exibição do progresso foi validada no visor da Moto II. [NÃO CONFIRMADO] Diferença semântica quando PP e QQ divergem no oficial. |
| `1C 10 0B 00` / `1C 10 0C 00` | Seta à esquerda / direita. `1C 00 00 00` limpa. `1C 01 01 NN` mostra a saída NN da rotatória. |
| `1C 10 07 00 [texto:15]` | Mostra texto na tela de navegação. Cada byte é o ASCII de uma letra, até 15 caracteres. `1C 10 07 00` sozinho limpa o texto. Usado no app oficial para anunciar rodovias. |
| `1C 01 00 01 41 31` / `1C 01 00 02 41 31` | O app oficial envia a indicação de navegação com o texto ASCII **A1** e repete o comando a cada quadro, aproximadamente uma vez por segundo. [NÃO CONFIRMADO] Significado do quarto byte nessas variantes. |
| `14 [D:4] [X:4] [V:4]` | Atualização durante a navegação (13 bytes). `D` é a distância percorrida em metros e `V` é a velocidade média em cm/s, ambos uint32 big-endian. O app oficial envia aproximadamente uma vez por segundo. |
| `14 [D:4] [X:4] [V:4] [T:4]` | Resumo final (17 bytes). Acrescenta `T`, duração em segundos, como uint32 big-endian. |
| `16 FF FF FF FF` | Abre o resumo após `14`. |
| `23 05 0A 05` e `26 07 FF 00 00 01 00` | Cinco bipes e uma piscada vermelha na aproximação de radar. Escritas separadas. |
| `23 01 0A 0A` e `26 03 FF FF FF 01 00` | Aviso curto de curva; no segundo nível, quantidade 2 em ambos. [NÃO CONFIRMADO] Unidade da duração do bipe e último campo de cada comando. |
| `15 [D:4] [X:4]` | Distância total percorrida. Primeiro uint32 big-endian em metros. Segundo campo desconhecido (zeros). Aparece na tela inicial do Moto II. |
| `1D 0F 0A` / `1D 00 00` | Mostra cachorro / limpa o aviso. |
| `1E [D:4] [X:4]` | Distância restante da rota em metros, uint32 big-endian. [NÃO CONFIRMADO] Significado de `X`. |
| `22 [H:1] [M:1]` | Tempo restante em horas e minutos. `22 00 07` indica 7 min. `22 00 FF` limpa o valor conforme o app oficial. A hora de chegada exibida acompanha a hora atual mais o tempo restante. |
| `25 [V:4]` | Limite de velocidade da via em cm/s, uint32 big-endian. `25 00 00 03 41` indica 30 km/h, `25 00 00 04 57` indica 40 km/h e `25 00 00 06 83` indica 60 km/h. |

A distância restante, o tempo restante e o limite de velocidade foram verificados no Moto II. O app oficial repetiu `25` aproximadamente uma vez por segundo, inclusive quando o limite permanecia igual.

Um quadro observado do app oficial foi `14 00 00 01 67 00 00 00 00 00 00 02 18`, com 359 m percorridos e velocidade média de 536 cm/s (19,3 km/h). [NÃO CONFIRMADO] Significado de `X` nas duas versões do `14`. Foram observados valores iguais a zero e diferentes de zero nesse campo.

## Minimapa (campos com codificação protobuf)

- `1F 00 18 0A` abre o quadro e `1F 20 08 01` aplica. Entre eles, `1F 10` introduz um registro. Em `08 <tipo> 12 <len> <dados>`, `08` é a tag do campo 1 (varint) e `12` a do campo 2 (delimitado por comprimento). Em `18 0A`, `18` é a tag do campo 3 (varint), valor 10. [NÃO CONFIRMADO] Nome e significado desse campo, e o esquema .proto completo.
- O tipo é varint e pode ocupar mais de um byte. Os tipos identificados incluem `01` para linha adiante, `02` para linha percorrida, `03` para ramais, `65..6D` para paradas 1–9, `C9 FF FF FF FF FF FF FF FF 01` para bandeira, `CA FF FF FF FF FF FF FF FF 01` para curva e `D0 FF FF FF FF FF FF FF FF 01` para radar.
- Os dados são pares X/Y em metros relativos ao cursor (X positivo = leste, Y positivo = norte). Cada registro começa com a origem anterior (0,0). Cada delta recebe ZigZag `(d << 1) xor (d >> 31)` e varint de base 128. O comprimento indica os bytes, antes dos pares.
- Exemplo observado: `1F 10 08 01 12 08 A7 04 E9 01 0C 0C 19 1A`. Tipo 1, 8 bytes, deltas (-276,-117), (+6,+6), (-13,+13). Posições acumuladas: (-276,-117), (-270,-111), (-283,-98).
- Registro acima de 20 bytes: tira o prefixo `1F 10`, divide em trechos de até 18 bytes e prefixa o primeiro com `1F 11`, os intermediários com `1F 12` e o último com `1F 13`. O quadro fecha depois de enviar os registros.

## Notificações (Moto II → Android)

Direção importa: um `04` sozinho é o probe (Android → Moto II). Mensagens que começam com `04` nesta tabela são notificações (Moto II → Android). Os opcodes ATT (`0x52`, `0x12`, `0x1B`) são separados do primeiro byte do payload.

| Payload | Uso |
| --- | --- |
| `05 4D 00 0F A5` | Exemplo de resposta ao probe `04`. |
| `04 04 00` | Finalizar viagem. |
| `04 08 00` / `04 07 00` | Pausar / retomar. |
| `04 0A 01` | Pular a parada atual. |
| `04 05 05 06 02` | Evento do botão direito durante a navegação. |
| `04 05 05 06 08` | Evento do botão esquerdo durante a navegação. |
| `04 03 05 06`, `04 05 01 01 08`, `04 09 06 00` | Exemplos de interação capturados. [NÃO CONFIRMADO] Semântica completa. |
| `0B 02` / `0B 03` | Coincidiram com aparecer / sumir o ícone circular associado a rumo. [NÃO CONFIRMADO] Causa exata, incluindo sensores inerciais. |
| `0B 01`, `0B 04`, `09 01 …` | Observados. [NÃO CONFIRMADO] Campos e condições. |

A rotação física do Moto II altera a orientação do minimapa. [NÃO CONFIRMADO] Catálogo completo de setas e ícones, semântica de `28 01`, `24 01`, marcador `C8…` e todos os opcodes do app oficial.
