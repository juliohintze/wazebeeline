import java.util.*;
import org.junit.runner.*;
import org.junit.runner.notification.*;

/** Machine-readable events for the unified runner. */
public class JvmReport extends RunListener {
    private final Set<Description> unsuccessful = new HashSet<>();

    private void record(Description test, String status) {
        System.out.println("JVM\t" + status + "\t" + test.getClassName() + "." + test.getMethodName());
    }

    public void testFailure(Failure failure) {
        unsuccessful.add(failure.getDescription());
        record(failure.getDescription(), "failed");
        System.err.println(failure.getTrace());
    }

    public void testIgnored(Description test) { record(test, "skipped"); }

    public void testAssumptionFailure(Failure failure) {
        unsuccessful.add(failure.getDescription());
        testIgnored(failure.getDescription());
    }

    public void testFinished(Description test) {
        if (!unsuccessful.contains(test)) record(test, "passed");
    }

    public static void main(String[] names) throws Exception {
        JUnitCore core = new JUnitCore();
        core.addListener(new JvmReport());
        Class<?>[] tests = new Class<?>[names.length];
        for (int i = 0; i < names.length; i++) tests[i] = Class.forName(names[i]);
        System.exit(core.run(tests).wasSuccessful() ? 0 : 1);
    }
}
