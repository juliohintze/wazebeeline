import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.Optional;
import org.junit.Test;
import static org.junit.Assert.*;

public class ProtocolTest {
    private static final class Transport implements Moto2Navigation.Transport {
        boolean ready = true;
        final List<String> writes = new ArrayList<>();
        public boolean isReady() { return ready; }
        public boolean isConnecting() { return false; }
        public void connect() { ready = true; }
        public void disconnect() { ready = false; }
        public void enqueue(byte[] packet) { writes.add(HexFormat.of().formatHex(packet)); }
    }

    private final Transport ble = new Transport();
    private final Moto2Navigation nav = new Moto2Navigation(ble, false);
    private final Moto2Navigation.Instruction turn =
            new Moto2Navigation.Instruction(Moto2Navigation.Arrow.ROUNDABOUT, 300, 3);

    private void tick(long now) {
        nav.update(now, Optional.of(turn), true, 1000, 500, 50, 5000, 75, 600, .5, 0, 2);
    }

    @Test public void BLE05_manualConnectionClearsRideAutomaticPreservesIt() {
        tick(0);
        assertEquals(List.of("0d0101", "15000001f400000000"), ble.writes);
        ble.writes.clear();
        new Moto2Navigation(ble, true).update(0, Optional.empty(), false, 0, 500, 0, 0, -1, -1, -1, 0, 1);
        assertEquals(List.of("16ffffffff", "0d0101", "15000001f400000000"), ble.writes);
    }

    @Test public void NAV01_NAV02_NAV04_completeFirstFrameInOrder() {
        nav.setNavigating(true);
        tick(0);
        assertEquals(List.of("2800", "0d0506", "1600000000", "2400", "15000001f400000000",
                "130002", "080000012c", "1c010103", "25000003e8", "140000003200000000000003e8",
                "1e00000258", "22010f", "1a08000800"), ble.writes);
    }

    @Test public void NAV11_NAV01_VIA02_pauseResumeAndReconnect() {
        nav.setNavigating(true);
        tick(0);
        ble.writes.clear();
        nav.setPaused(true);
        tick(10);
        String summary = "140000003200000000000003e800000005";
        assertEquals(List.of(summary, "2402"), ble.writes);
        ble.writes.clear();
        tick(1100);
        assertFalse(ble.writes.stream().anyMatch(p -> p.matches("(14|24|1d).*")));
        ble.ready = false;
        tick(1200);
        ble.ready = true;
        tick(1300);
        assertTrue(ble.writes.contains("2402"));
        assertFalse(ble.writes.contains("2400"));
        ble.writes.clear();
        nav.setPaused(false);
        tick(1310);
        tick(1320);
        assertEquals(List.of(summary, "2400", "1d050a"), ble.writes);
    }

    @Test public void NAV01_cadenceAndWake() {
        nav.setNavigating(true);
        tick(0);
        ble.writes.clear();
        tick(999);
        assertTrue(ble.writes.isEmpty());
        tick(1000);
        assertEquals(8, ble.writes.size());
        tick(119999);
        assertFalse(ble.writes.contains("2800"));
        ble.writes.clear();
        tick(120000);
        assertEquals(List.of("2800"), ble.writes);
    }

    @Test public void NAV01_reconnectReopensDisplayWithoutResettingSameRide() {
        nav.setNavigating(true);
        tick(0);
        ble.writes.clear();
        ble.disconnect();
        tick(1000);
        assertTrue(ble.writes.isEmpty());
        ble.connect();
        tick(2000);
        assertEquals(List.of("2800", "0d0506", "2400"), ble.writes.subList(0, 3));
        assertFalse(ble.writes.contains("1600000000"));
        assertTrue(ble.writes.contains("1c010103"));
    }

    @Test public void NAV03_onlyExplicitArrivalSendsDestinationIcon() {
        nav.setNavigating(true);
        var straight = Moto2Guidance.nextInstruction(new Moto2Route.Markers(), 500, 120);
        nav.update(0, straight, false, 0, 0, 0, 0, -1, 120, -1, 0, 1);
        assertTrue(ble.writes.contains("0800000078"));
        assertTrue(ble.writes.contains("1c000000"));
        assertFalse(ble.writes.contains("1c100000"));
        ble.writes.clear();
        var arrival = new Moto2Navigation.Instruction(Moto2Guidance.arrow("APPROACHING_DESTINATION", 0), 0, 0);
        nav.update(1000, Optional.of(arrival), false, 0, 0, 0, 0, -1, 5, -1, 0, 1);
        assertTrue(ble.writes.contains("0800000000"));
        assertTrue(ble.writes.contains("1c100000"));
        assertFalse(ble.writes.contains("1c000000"));
    }

    @Test public void NAV02_allArrowCodesAndUnsignedDistance() {
        nav.setNavigating(true);
        long now = 0;
        for (var arrow : Moto2Navigation.Arrow.values()) {
            String code = switch (arrow) {
                case LEFT -> "100b00";
                case RIGHT -> "100c00";
                case OFF_RAMP_SLIGHT_LEFT -> "101800";
                case OFF_RAMP_SLIGHT_RIGHT -> "101900";
                case U_TURN_LEFT -> "102800";
                case ROUNDABOUT -> "0101ff";
                case ROUNDABOUT_STRAIGHT -> "102700";
                case ROUNDABOUT_U -> "102300";
                case ROUNDABOUT_RIGHT -> "102200";
                case ROUNDABOUT_LEFT -> "102100";
                case DESTINATION -> "100000";
                case CLEAR -> "000000";
            };
            ble.writes.clear();
            var instruction = new Moto2Navigation.Instruction(arrow, 0xffffffffL, 255);
            nav.update(now, Optional.of(instruction), false, 0, 0, 0, 0, -1, -1, -1, 0, 1);
            now += 1000;
            assertTrue(ble.writes.contains("08ffffffff"));
            assertTrue(arrow.name(), ble.writes.contains("1c" + code));
        }
        assertThrows(IllegalArgumentException.class,
                () -> new Moto2Navigation.Instruction(Moto2Navigation.Arrow.LEFT, -1, 0));
    }

    @Test public void NAV04_NAV07_unknownMetricsAndDisabledLimit() {
        nav.setNavigating(true);
        nav.update(0, Optional.empty(), false, 1000, 0, 0, 0, -1, -1, -1, 0, 1);
        assertTrue(ble.writes.contains("2200ff"));
        assertTrue(ble.writes.contains("1affffffff"));
        assertFalse(ble.writes.stream().anyMatch(s -> s.startsWith("25") || s.startsWith("1e")));
        ble.writes.clear();
        nav.update(1000, Optional.empty(), false, 0, 0, 0, 0, 99999, 0, 1, 1, 2);
        assertTrue(ble.writes.contains("22fe3b"));
        assertTrue(ble.writes.contains("1a0fff0fff"));
        assertTrue(ble.writes.contains("130102"));
        nav.sendSpeedLimit(0);
        assertTrue(ble.writes.contains("2500000000"));
    }

    @Test public void VIA02_NAV08_summaryIncludesDurationAndEndsRide() {
        nav.sendTripSummary(50, 10000);
        assertEquals(List.of("140000003200000000000001f40000000a", "16ffffffff"), ble.writes);
        ble.writes.clear();
        nav.sendTripSummary(0, 0);
        assertEquals("14" + "00".repeat(16), ble.writes.get(0));
        ble.writes.clear();
        ble.disconnect();
        nav.sendTripSummary(50, 10000);
        assertTrue(ble.writes.isEmpty());
    }

    @Test public void ALT01_ALT03_beepsAndLeds() {
        nav.alertManeuver(1);
        nav.alertManeuver(2);
        nav.alertRadar();
        assertEquals(List.of("23010a0a", "2603ffffff0100", "23020a0a", "2603ffffff0200",
                "23050a05", "2607ff00000100"), ble.writes);
    }

    @Test public void DST03_textLimitAndRestorationOfRoundabout() {
        nav.setNavigating(true);
        nav.showText("123456789012345");
        tick(0);
        assertTrue(ble.writes.contains("1c010103313233343536373839303132333435"));
        assertThrows(IllegalArgumentException.class, () -> nav.showText("1234567890123456"));
        ble.writes.clear();
        nav.showText("ABC");
        nav.showText("ABC");
        tick(500);
        assertEquals(List.of("1c010103414243"), ble.writes);
        nav.clearText();
        assertEquals("1c010103", ble.writes.get(ble.writes.size() - 1));
    }

    @Test public void DST01_emptyListAndSavedPlaceOrder() {
        assertEquals("Sao Paulo", Moto2Destinations.displayName(" São Paulo "));
        assertEquals("2b50", HexFormat.of().formatHex(Moto2Destinations.encode(List.of()).get(0)));
        var packets = Moto2Destinations.encode(List.of("A", "B"));
        assertEquals(1, packets.size());
        assertEquals("2b500a0508011a01410a07080110011a0142", HexFormat.of().formatHex(packets.get(0)));
    }

    @Test public void BLE02_DST01_destinationFragmentBoundaries() {
        var packets = Moto2Destinations.encode(List.of("A".repeat(48)));
        assertEquals(3, packets.size());
        for (int i = 0; i < packets.size(); i++) {
            byte[] packet = packets.get(i);
            assertEquals(20, packet.length);
            assertEquals(0x2b, packet[0]);
            assertEquals(0x51 + i, packet[1]);
        }
    }
}
