import brut.androlib.smali.SmaliBuilder;
import com.android.tools.smali.dexlib2.Opcodes;
import com.android.tools.smali.dexlib2.writer.builder.DexBuilder;
import com.android.tools.smali.dexlib2.writer.io.FileDataStore;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.TreeMap;

/** Assembles one dex directory with the same smali parser used by apktool. */
class AssembleSmali {
    public static void main(String[] args) throws Exception {
        int api = 23;
        var parser = new SmaliBuilder(api);
        var dex = new DexBuilder(new Opcodes(api));
        // An optional overlay contains only the changed and added files.
        var files = new TreeMap<Path, Path>();
        for (String directory : args.length == 3 ? new String[]{args[0], args[2]} : new String[]{args[0]}) {
            Path root = Path.of(directory);
            try (var sources = Files.walk(root)) {
                sources.filter(path -> path.toString().endsWith(".smali"))
                        .forEach(path -> files.put(root.relativize(path), path));
            }
        }
        for (Path source : files.values()) {
            if (!parser.buildFile(source.toFile(), dex)) {
                throw new IllegalArgumentException("Could not assemble " + source);
            }
        }
        var output = new FileDataStore(Path.of(args[1]).toFile());
        try {
            dex.writeTo(output);
        } finally {
            output.raf.close();
        }
    }
}
