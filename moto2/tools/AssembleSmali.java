import brut.androlib.smali.SmaliBuilder;
import com.android.tools.smali.dexlib2.Opcodes;
import com.android.tools.smali.dexlib2.writer.builder.DexBuilder;
import com.android.tools.smali.dexlib2.writer.io.FileDataStore;
import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;

/** Assembles one dex directory with the same smali parser used by apktool. */
class AssembleSmali {
    public static void main(String[] args) throws Exception {
        int api = 23;
        var parser = new SmaliBuilder(api);
        var dex = new DexBuilder(new Opcodes(api));
        try (var sources = Files.walk(Path.of(args[0]))) {
            for (Path source : sources.filter(path -> path.toString().endsWith(".smali")).sorted().toList()) {
                if (!parser.buildFile(source.toFile(), dex)) {
                    throw new IllegalArgumentException("Could not assemble " + source);
                }
            }
        }
        var output = new FileDataStore(new File(args[1]));
        try {
            dex.writeTo(output);
        } finally {
            output.raf.close();
        }
    }
}
