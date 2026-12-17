import java.util.concurrent.atomic.AtomicBoolean;
import org.junit.Test;
import static org.junit.Assert.*;

public class WaypointRequestTest {
    @Test public void DST07_ordinaryRerouteDoesNotConsumeAStop() {
        assertFalse(Moto2WaypointRequest.consume());
        new Moto2WaypointRequest(() -> {
            assertTrue(Moto2WaypointRequest.consume());
            assertFalse(Moto2WaypointRequest.consume());
        }).run();
        assertFalse(Moto2WaypointRequest.consume());
    }

    @Test public void DST06_pendingRequestNeverCrossesThreads() {
        var other = new AtomicBoolean(true);
        new Moto2WaypointRequest(() -> {
            Thread thread = new Thread(() -> other.set(Moto2WaypointRequest.consume()));
            thread.start();
            try { thread.join(); }
            catch (InterruptedException error) { throw new AssertionError(error); }
            assertFalse(other.get());
            assertTrue(Moto2WaypointRequest.consume());
        }).run();
    }

    @Test public void DST07_noWaypointOrFailedCallbackDoesNotAffectLaterReroutes() {
        new Moto2WaypointRequest(() -> {}).run();
        assertFalse(Moto2WaypointRequest.consume());
        assertThrows(IllegalStateException.class, () -> new Moto2WaypointRequest(() -> {
            throw new IllegalStateException();
        }).run());
        assertFalse(Moto2WaypointRequest.consume());
    }
}
