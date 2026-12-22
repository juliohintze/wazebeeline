import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.Objects;
import java.util.Optional;

/** Drives the Moto II display. Call from the same event loop as the BLE transport. */
public final class Moto2Navigation {
    private static final int CLEAR_INDICATOR = 0;
    public enum Arrow {
        LEFT, RIGHT, OFF_RAMP_SLIGHT_LEFT, OFF_RAMP_SLIGHT_RIGHT, U_TURN_LEFT, ROUNDABOUT,
        ROUNDABOUT_LEFT, ROUNDABOUT_RIGHT, ROUNDABOUT_U, ROUNDABOUT_STRAIGHT, DESTINATION, CLEAR
    }

    public record Instruction(Arrow arrow, long meters, int exit) {
        public Instruction {
            Objects.requireNonNull(arrow);
            if (meters < 0 || meters > 0xffff_ffffL) {
                throw new IllegalArgumentException("Distance must be an unsigned 32-bit value");
            }
            if (arrow == Arrow.ROUNDABOUT && (exit < 1 || exit > 255)) {
                throw new IllegalArgumentException("Roundabout exit must be between 1 and 255");
            }
        }
    }

    public interface Transport {
        /** True only after discovering both characteristics and enabling notifications. */
        boolean isReady();

        boolean isConnecting();

        void connect();

        void disconnect();

        /** Queue a write. The transport serializes writes and drops pending work on disconnect. */
        void enqueue(byte[] payload);

        default void openNavigationOnConnect() { enqueue(new byte[]{0x0d, 5, 6}); }
        default void cancelNavigationOpen() {}
    }

    private final Transport transport;
    private final boolean clearPreviousRideOnConnect;
    private boolean connectionReady;
    private boolean navigates;
    private boolean initializedTrip;
    private boolean displayOpen;
    private byte[] navigationText = new byte[0];
    private int junctionIndicator = CLEAR_INDICATOR;
    private int junctionParameter;
    private long nextWake;
    private long nextFrame;
    private long nextMetrics;

    public Moto2Navigation(Transport transport, boolean clearPreviousRideOnConnect) {
        this.transport = Objects.requireNonNull(transport);
        this.clearPreviousRideOnConnect = clearPreviousRideOnConnect;
    }

    public boolean isReady() {
        return transport.isReady();
    }

    public void toggleConnection() {
        if (transport.isReady() || transport.isConnecting()) {
            transport.disconnect();
            displayOpen = false;
        } else {
            transport.connect();
        }
    }

    private boolean paused;
    private boolean displayedPaused;

    void setPaused(boolean value) {
        paused = value;
    }

    public void setNavigating(boolean active) {
        if (navigates == active) {
            return;
        }
        navigates = active;
        if (!active) transport.cancelNavigationOpen();
        initializedTrip = false;
        displayOpen = false;
    }

    public void sendTripSummary(double meters, long durationMillis) {
        if (!transport.isReady()) {
            return;
        }
        transport.enqueue(rideStats(meters, durationMillis, true));
        endRide();
    }

    void sendTotalDistance(double totalMeters) {
        transport.enqueue(ByteBuffer.allocate(9)
                .put((byte) 0x15)
                .putInt(unsignedField(totalMeters))
                .putInt(0)
                .array());
    }

    private static byte[] rideStats(double meters, long durationMillis, boolean includeDuration) {
        double averageCmPerSecond = durationMillis == 0 ? 0 : meters * 100_000 / durationMillis;
        ByteBuffer stats = ByteBuffer.allocate(includeDuration ? 17 : 13)
                .put((byte) 0x14)
                .putInt(unsignedField(meters))
                .putInt(0) // Unknown field, observed as zero in the capture.
                .putInt(unsignedField(averageCmPerSecond));
        if (includeDuration) {
            stats.putInt(unsignedField(durationMillis / 1_000));
        }
        return stats.array();
    }

    private void endRide() {
        send(0x16, 0xff, 0xff, 0xff, 0xff);
    }

    private static int unsignedField(double value) {
        return (int) Math.min(0xffff_ffffL, Math.max(0, Math.round(value)));
    }

    /** Invoke on readiness changes and periodically, using Android elapsed realtime. */
    public void update(long nowMillis, Optional<Instruction> instruction,
                       boolean showSpeedLimit, int speedLimitCmPerSecond,
                       double totalMeters, double tripMeters, long tripDurationMillis,
                       int remainingMinutes, int remainingMeters,
                       double routeProgress, int stageIndex, int stageCount) {
        if (!transport.isReady()) {
            connectionReady = false;
            displayOpen = false;
            navigationText = new byte[0];
            return;
        }
        boolean justConnected = !connectionReady;
        connectionReady = true;
        if (!navigates) {
            if (justConnected) {
                if (clearPreviousRideOnConnect) {
                    endRide();
                }
                send(0x0d, 0x01, 0x01);
                sendTotalDistance(totalMeters);
            }
            return;
        }
        if (!displayOpen) {
            junctionIndicator = CLEAR_INDICATOR;
            junctionParameter = 0;
            send(0x28, 0x00);
            if (justConnected) transport.openNavigationOnConnect();
            else send(0x0d, 0x05, 0x06);
            if (!initializedTrip) {
                send(0x16, 0x00, 0x00, 0x00, 0x00);
                initializedTrip = true;
            }
            displayedPaused = false;
            if (!paused) send(0x24, 0x00);
            displayOpen = true;
            nextWake = nowMillis + 120_000;
            nextFrame = nowMillis;
            nextMetrics = nowMillis;
        }
        if (paused != displayedPaused) {
            transport.enqueue(rideStats(tripMeters, tripDurationMillis, true));
            send(0x24, paused ? 0x02 : 0x00);
            if (!paused) send(0x1d, 0x05, 0x0a);
            displayedPaused = paused;
        }
        if (nowMillis >= nextWake) {
            send(0x28, 0x00);
            nextWake = nowMillis + 120_000;
        }
        if (justConnected) {
            sendTotalDistance(totalMeters);
        }
        if (nowMillis >= nextFrame) {
            send(0x13, stageIndex, stageCount);
            if (instruction.isPresent()) {
                sendInstruction(instruction.get());
            } else if (navigationText.length != 0) {
                sendJunctionIndicator();
            }
            nextFrame = nowMillis + 1_000;
        }
        if (nowMillis >= nextMetrics) {
            if (showSpeedLimit) {
                sendSpeedLimit(speedLimitCmPerSecond);
            }
            if (!paused) transport.enqueue(rideStats(tripMeters, tripDurationMillis, false));
            if (remainingMeters >= 0) {
                transport.enqueue(ByteBuffer.allocate(5)
                        .put((byte) 0x1e)
                        .putInt(remainingMeters)
                        .array());
            }
            if (remainingMinutes < 0) {
                send(0x22, 0, 0xff);
            } else {
                int minutes = Math.min(remainingMinutes, 254 * 60 + 59);
                send(0x22, minutes / 60, minutes % 60);
            }
            int progress = routeProgress < 0 ? 0xffff : (int) Math.round(routeProgress * 0x0fff);
            transport.enqueue(ByteBuffer.allocate(5)
                    .put((byte) 0x1a)
                    .putShort((short) progress)
                    .putShort((short) progress)
                    .array());
            nextMetrics = nowMillis + 1_000;
        }
    }

    void sendSpeedLimit(int speedLimitCmPerSecond) {
        transport.enqueue(ByteBuffer.allocate(5)
                .put((byte) 0x25)
                .putInt(speedLimitCmPerSecond)
                .array());
    }

    private void sendInstruction(Instruction instruction) {
        long meters = instruction.meters();
        send(0x08, (int) (meters >>> 24), (int) (meters >>> 16),
                (int) (meters >>> 8), (int) meters);
        junctionIndicator = switch (instruction.arrow()) {
            case LEFT -> 0x100b;
            case U_TURN_LEFT -> 0x1028;
            case RIGHT -> 0x100c;
            case OFF_RAMP_SLIGHT_LEFT -> 0x1018;
            case OFF_RAMP_SLIGHT_RIGHT -> 0x1019;
            case ROUNDABOUT -> 0x0101;
            case ROUNDABOUT_STRAIGHT -> 0x1027;
            case ROUNDABOUT_U -> 0x1023;
            case ROUNDABOUT_RIGHT -> 0x1022;
            case ROUNDABOUT_LEFT -> 0x1021;
            case DESTINATION -> 0x1000;
            case CLEAR -> CLEAR_INDICATOR;
        };
        junctionParameter = instruction.arrow() == Arrow.ROUNDABOUT ? instruction.exit() : 0;
        sendJunctionIndicator();
    }

    void showText(String text) {
        byte[] encoded = text.getBytes(StandardCharsets.US_ASCII);
        if (encoded.length > Moto2Strings.DISPLAY_LIMIT) {
            throw new IllegalArgumentException("Moto II navigation text is limited to 15 bytes");
        }
        if (java.util.Arrays.equals(navigationText, encoded)) return;
        navigationText = encoded;
        if (displayOpen && navigates && transport.isReady()) sendJunctionIndicator();
    }

    void clearText() {
        if (navigationText.length != 0) {
            navigationText = new byte[0];
            sendJunctionIndicator();
        }
    }

    private void sendJunctionIndicator() {
        ByteBuffer packet = ByteBuffer.allocate(4 + navigationText.length)
                .put((byte) 0x1c).putShort((short) junctionIndicator).put((byte) junctionParameter)
                .put(navigationText);
        transport.enqueue(packet.array());
    }

    void alertManeuver(int count) {
        send(0x23, count, 0x0a, 0x0a);
        send(0x26, 0x03, 0xff, 0xff, 0xff, count, 0x00);
    }

    void alertRadar() {
        send(0x23, 0x05, 0x0a, 0x05);
        send(0x26, 0x07, 0xff, 0x00, 0x00, 0x01, 0x00);
    }

    private void send(int... values) {
        byte[] payload = new byte[values.length];
        for (int i = 0; i < values.length; i++) {
            payload[i] = (byte) values[i];
        }
        transport.enqueue(payload);
    }
}
