import android.location.Location;
import java.util.ArrayList;
import java.util.List;
import java.util.HexFormat;
import org.junit.Test;
import static org.junit.Assert.*;

public class RouteTest {
    private final int[] north = {0, 0, 10000, 0};
    private final Moto2RouteProgress progress = new Moto2RouteProgress();

    private Location fix(long millis, int meters) {
        return new Location(millis, meters / 111195.0, 10, 20);
    }

    @Test public void GPS02_estimateStopsAfterEightSecondsAndCannotOvershoot() {
        progress.anchor(north, fix(0, 0), 0);
        for (int i = 1; i <= 9; i++) progress.update(north, fix(i * 1000, i * 10));
        assertEquals(20, progress.remaining(100));
        assertEquals(0, progress.remaining(50));
        assertEquals(-1, progress.remaining(-1));
        progress.reset();
        assertEquals(100, progress.remaining(100));
    }

    @Test public void GPS02_gapFreezesUntilNextOfficialDistance() {
        progress.anchor(north, fix(0, 0), 2500);
        progress.update(north, fix(2500, 25));
        progress.update(north, fix(5001, 50));
        progress.update(north, fix(6001, 60));
        assertEquals(75, progress.remaining(100));
        progress.anchor(north, fix(6001, 60), 6001);
        progress.update(north, fix(7001, 70));
        assertEquals(30, progress.remaining(40));
    }

    @Test public void GPS02_poorFixOrImpossibleJumpFreezesAdvance() {
        for (Location invalid : List.of(fix(2000, 40), fix(2000, 4),
                new Location(2000, .00018, 10, 21), new Location(2000, .00018, Float.NaN, 5))) {
            progress.anchor(north, fix(0, 0), 0);
            progress.update(north, fix(1000, 10));
            progress.update(north, invalid);
            assertEquals(90, progress.remaining(100));
        }
    }

    @Test public void GPS02_ambiguousReturnAndOldAnchorAreRejected() {
        assertTrue(Double.isNaN(Moto2Route.progressOffset(new int[]{0,0,1000,0,0,0}, .0001, 0)));
        progress.anchor(north, fix(0, 0), 2501);
        progress.update(north, fix(1000, 10));
        assertEquals(100, progress.remaining(100));
    }

    @Test public void MAP01_headingWrapSpeedAndFrameBoundaries() {
        var packets = Moto2Route.frame(north, null, 0, 0, -90, 1861, List.of(), null, -1,
                null, List.of(), List.of(), null, new Moto2Route.MapViewport(270, 1861));
        var hex = HexFormat.of();
        assertEquals("12010e000100000745", hex.formatHex(packets.get(0)));
        assertEquals("1f00180a", hex.formatHex(packets.get(1)));
        assertEquals("1f200801", hex.formatHex(packets.get(packets.size() - 1)));
        assertTrue(packets.stream().allMatch(p -> p.length <= 20));
    }

    @Test public void ALT02_cameraIconAndPositionDeduplication() {
        assertTrue(Moto2Route.isRadarIcon("img/bigpin_speed_camera@2x.png"));
        assertFalse(Moto2Route.isRadarIcon("img/bigpin_other.png"));
        var origin = new Moto2Route.Camera(0, 0);
        assertTrue(Moto2Route.sameCamera(origin, new Moto2Route.Camera(134, 0)));
        assertFalse(Moto2Route.sameCamera(origin, new Moto2Route.Camera(136, 0)));
    }

    @Test public void ALT03_ALT04_onlyReportsAheadWithinEachRange() {
        var cameras = new ArrayList<Moto2Route.Camera>();
        var police = new ArrayList<Integer>();
        var near = new Moto2Route.Camera(2348, 0);
        Moto2Route.frame(north, null, .001, 0, 0, true,
                List.of(near, new Moto2Route.Camera(2600, 0), new Moto2Route.Camera(900, 0)),
                null, -1, cameras::add, List.of(),
                List.of(new Moto2Route.RouteReport(1, 3697, 0), new Moto2Route.RouteReport(2, 3699, 0),
                        new Moto2Route.RouteReport(3, 900, 0)), (report, distance) -> police.add(report.id()));
        assertEquals(List.of(near), cameras);
        assertEquals(List.of(1), police);
    }

    @Test public void ALT06_safetyMarkerAndRange() {
        var near = new Moto2Route.RouteReport(1, 1500, 0, true);
        assertNotEquals(near, new Moto2Route.RouteReport(1, 1500, 0));
        var reports = List.of(near, new Moto2Route.RouteReport(2, 3699, 0, true),
                new Moto2Route.RouteReport(3, 900, 0, true));
        var alerts = new ArrayList<Integer>();
        var packets = Moto2Route.frame(north, null, .001, 0, 0, true, List.of(), null, -1,
                null, List.of(), reports, (r, d) -> alerts.add(r.id()));
        assertEquals(List.of(1), alerts);
        var markers = packets.stream().map(HexFormat.of()::formatHex)
                .filter(p -> p.startsWith("1f1008c9") || p.startsWith("1f1008cd")).toList();
        assertTrue(markers.size() >= 2);
        assertTrue(markers.get(0).startsWith("1f1008c9"));
        assertEquals(markers.get(0).replaceFirst("08c9", "08cd"), markers.get(1));
        Moto2Route.frame(north, null, .001, .0005, 0, true, List.of(), null, -1,
                null, List.of(), reports, (r, d) -> fail("off route"));
    }

    @Test public void ALT06_NAV11_combinedSignalsAndCancellationFilter() {
        var alert = new Moto2Menu.SafetyAlert();
        var sent = new ArrayList<byte[]>();
        assertFalse(alert.pulse(sent::add));
        alert.start(sent::add);
        assertEquals(2000, Moto2Menu.SafetyAlert.INTERVAL_MS);
        for (int i = 0; i < 4; i++) assertEquals(i < 3, alert.pulse(sent::add));
        assertFalse(alert.pulse(sent::add));
        assertEquals(5, sent.size());
        assertEquals("2302c8c8", HexFormat.of().formatHex(sent.get(0)));
        for (var packet : sent.subList(1, 5)) {
            assertEquals("2605ff80000100", HexFormat.of().formatHex(packet));
            assertTrue(Moto2Menu.SafetyAlert.isPulse(packet.clone()));
        }
        assertFalse(Moto2Menu.SafetyAlert.isPulse(HexFormat.of().parseHex("260500ff000100")));
    }

    @Test public void ALT05_offRouteSuppressesBothAlerts() {
        Moto2Route.frame(north, null, .001, .0005, 0, true,
                List.of(new Moto2Route.Camera(1500, 0)), null, -1, camera -> fail("radar"),
                List.of(), List.of(new Moto2Route.RouteReport(1, 1500, 0)), (p, distance) -> fail("police"));
    }
}
