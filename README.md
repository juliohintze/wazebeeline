# Waze com Beeline Moto II

Este projeto integra o **Beeline Moto II** ao Waze para Android por Bluetooth Low Energy (BLE). Você fornece o APK original do Waze, aplica os patches no computador e instala a versão modificada no celular. A integração roda dentro do próprio Waze e envia ao Moto II as instruções de navegação, o minimapa, os alertas e os locais salvos.

É um projeto experimental e independente, sem vínculo com o Waze ou a Beeline. **O ChatGPT foi usado intensivamente para escrever o código**, incluindo grande parte da integração em Java, dos patches em smali e dos scripts de build.

## Funcionalidades

| Área | O que foi integrado |
| --- | --- |
| Bluetooth e configurações | Página **Beeline** nas configurações do Waze para parear, conectar e desconectar. Opções de conexão automática e de exibição do limite de velocidade. Exibe bateria, versão de hardware e firmware do Moto II quando disponíveis. |
| Navegação | Setas, saídas de rotatória, distância até a próxima manobra, tempo e distância restantes, progresso da rota e limite de velocidade. O visor é mantido ativo durante a navegação e volta à rota quando a conexão é restabelecida. |
| Minimapa | Traçado percorrido e restante, orientação pelo rumo, ramais e marcadores de curvas, paradas, chegada, radares e ocorrências policiais. O renderizador pode estimar a posição ao longo da rota entre leituras de GPS. |
| Alertas | Bipes e sinalização por LED nas aproximações de curvas e radares. Ocorrências de polícia fornecidas pelo Waze aparecem com um ícone no minimapa e podem acionar bipes e uma sequência de LED azul e vermelho. |
| Viagem | Distância percorrida e velocidade média durante a rota. O resumo final acrescenta a duração. A integração também envia a quilometragem acumulada para a tela inicial do Moto II. |
| Comandos pelo Moto II | Encerrar a navegação do Waze, pular a parada atual e escolher destinos ou paradas pelos menus do aparelho. |
| Relógio e bateria | Sincroniza a hora local do Android e envia ao visor o nível de bateria do celular. Lê a bateria do Moto II quando o aparelho disponibiliza o serviço BLE correspondente. |
| Diagnóstico | Registro de pacotes BLE no Logcat, histórico de renderização do minimapa em JSON, captura manual pelo botão do Moto II e envio de pacotes BLE brutos por ADB. |

### Busca e locais salvos

Durante a navegação, **segure o botão esquerdo** do Moto II para abrir o **menu de busca**. O menu oferece **Postos**, **Estacionamentos** e **Locais salvos**. Use os botões esquerdo e direito para alternar entre categorias ou resultados. Confirme o resultado segurando o botão esquerdo para adicioná-lo como parada. Se a rota já tiver uma parada, o visor pede confirmação antes de trocá-la. Confirme segurando novamente o botão esquerdo.
Para sair do menu, não pressione nada por alguns segundos.

A **tela integrada de locais salvos** do Moto II é um fluxo separado. A integração sincroniza a lista do Waze com o aparelho quando detecta firmware a partir da versão **4.3**. Escolher um destino nessa tela solicita ao Waze que inicie a rota.

## Build e instalação

### 1. Prepare o ambiente

- Baixe ou clone este repositório e abra um terminal na raiz.
- Tenha **Bash** (Git Bash no Windows), **Python 3**, **Node.js**, **JDK 17 ou mais recente** e o JAR do **Apktool 3.0.3**.
- Instale o **Android SDK** com uma plataforma que contenha `android.jar`, **Build Tools 36.0.0** (versão usada na validação) e **Platform Tools** para usar o `adb`.
- Configure `JAVA_HOME` e `ANDROID_HOME` apontando para o JDK e o SDK. Deixe Python, Node.js e ADB no `PATH`. Se o script não encontrar o Apktool, defina `APKTOOL_JAR` com o caminho do arquivo. Use `PYTHON` para indicar outro interpretador se necessário.
- Use um celular **Android 13 ou mais recente**, com arquitetura **ARM64**, e um **Beeline Moto II**.

### 2. Forneça os APKs originais

Crie a pasta `waze-apks/` na raiz e coloque nela os arquivos do mesmo conjunto do **Waze 5.28.5.0**. O projeto distribui os patches e o código da integração. Os APKs são insumos locais.

```text
waze-apks/
├── waze.apk                       (ou base.apk)
├── split_config.arm64_v8a.apk
├── split_config.en.apk
├── split_config.pt.apk
└── split_config.xxhdpi.apk
```

O SHA-256 do APK base compatível é `1f750512e91edc28e0eccd9ee939068369aa9e397298296c7bc05687856ac094`. O build valida esse hash, e o patch nativo também valida a biblioteca do split ARM64. Os patches dependem dessa versão específica do Waze.

### 3. Gere os APKs assinados

```bash
bash moto2/build-test-apks.sh
```

O script já automatiza a decodificação, a aplicação dos patches, a compilação do Java, a remontagem dos DEX, o patch do split ARM64, o alinhamento e a assinatura. As saídas ficam em `moto2/test-apks/`. Guarde a chave `moto2/build/moto2-test.p12` para instalar builds futuros como atualizações com a mesma assinatura.

### 4. Instale e abra o Waze

Ative a depuração USB, conecte o celular e autorize o computador. Na raiz do projeto, verifique a conexão e instale os splits juntos:

```bash
adb devices
adb install-multiple -r \
  moto2/test-apks/base.apk \
  moto2/test-apks/split_config.arm64_v8a.apk \
  moto2/test-apks/split_config.en.apk \
  moto2/test-apks/split_config.pt.apk \
  moto2/test-apks/split_config.xxhdpi.apk
```

A versão modificada usa o mesmo identificador `com.waze` do app oficial e uma assinatura local. Se o Android informar conflito de assinatura, será preciso desinstalar a versão instalada antes da primeira instalação desse build. A desinstalação pode apagar os dados locais do app. As atualizações assinadas com a mesma chave podem usar o comando acima para preservar os dados.

Abra o Waze, vá a **Configurações → Beeline → Parear dispositivo**, autorize o acesso ao Bluetooth e selecione a Moto II com ela em modo de pareamento. Se o aparelho já estiver pareado, toque nele na página **Beeline** para conectar. Inicie uma rota para ver as instruções no visor.

## Diagnóstico

Para acompanhar os pacotes enviados e recebidos pelo Bluetooth, use:

```bash
adb logcat -v threadtime Moto2Ble:I Moto2Render:I Moto2Radar:I Moto2Police:I '*:S'
```

- **Histórico automático.** Durante uma navegação com a Moto II conectada e posição GPS disponível, o app guarda até 50 quadros recentes do minimapa em `moto2-render`.
- **Captura manual.** Durante a navegação, com o menu de busca fechado, dê **um toque no botão direito** da Moto II (evento BLE `04 05 05 06 02`). O app salva até 20 quadros recentes da rota em `moto2-debug` e mostra **Registro salvo** no visor após a gravação.
- **Envio bruto por ADB.** Com o Waze aberto e a Moto II conectada, passe de 1 a 20 bytes no parâmetro `hex`. O app envia os bytes em uma única escrita BLE, na ordem fornecida. O exemplo abaixo envia `26 03 00 FF 00 03 00` para acionar três piscadas verdes.

```bash
adb shell am broadcast --receiver-foreground -a com.waze.moto2.SEND_BLE -p com.waze --es hex 260300FF000300
```

`queued` indica que o app aceitou o pacote. Procure a linha `TX` correspondente no Logcat para conferir os bytes enviados.

Para copiar os registros, use destinos locais novos a cada coleta:

```bash
adb pull /sdcard/Android/data/com.waze/files/moto2-render ./moto2-render-coleta
adb pull /sdcard/Android/data/com.waze/files/moto2-debug ./moto2-debug-coleta
```

Os JSONs podem conter coordenadas, traçado, horários e pacotes BLE. Revise os arquivos antes de compartilhá-los. Mantenha os APKs, o smali decompilado, as capturas e a chave de assinatura fora do Git.

Para mais detalhes, consulte o [protocolo BLE](docs/protocolo-moto2.md) e as [notas de build e edição de smali](moto2/README.md).
