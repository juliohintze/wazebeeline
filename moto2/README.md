# Build local da integração Moto II

Use Bash, Python 3, Node.js, Apktool 3.0.3, JDK 17 ou superior e Android SDK com uma plataforma instalada e os Build Tools. No Windows, use o Git Bash. Configure `JAVA_HOME` e `ANDROID_HOME` e disponibilize Python e Node.js no PATH. Se necessário, defina `PYTHON` com o caminho do interpretador e `APKTOOL_JAR` com o caminho do JAR do Apktool.

Coloque o APK base original do Waze 5.28.5.0 em `waze-apks/waze.apk` ou `waze-apks/base.apk`, junto com os splits do conjunto original. O APK base precisa ter o SHA-256 `1f750512e91edc28e0eccd9ee939068369aa9e397298296c7bc05687856ac094`.

Na raiz do projeto, rode `bash moto2/build-test-apks.sh`. Os APKs assinados ficam em `moto2/test-apks/`. Guarde a chave local em `moto2/build/moto2-test.p12` se quiser manter a mesma assinatura.

Para experimentar no smali, decodifique o APK original com `apktool d -r --no-assets -o <pasta> waze-apks/waze.apk` e rode `python moto2/patch-waze.py <pasta>`. O script confere o SHA-256 dos arquivos antes e depois das edições previstas. Nos patches, os intervalos usam índices de linha iniciados em zero, com o fim exclusivo. Nas substituições, um número referencia uma linha do smali original gerado localmente.

O build padrão recria o smali em uma pasta temporária. Para incluir uma mudança de forma permanente, edite o código da integração ou os patches. Mantenha os APKs, o smali decompilado, os diffs locais e a chave de assinatura fora do repositório público.
