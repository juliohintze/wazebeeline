import java.util.Optional;

/** Navigation calculations and per-trip alert state, independent of Android callbacks. */
final class Moto2Guidance {
    private Moto2Navigation.Instruction lastAlertInstruction;
    private Moto2Route.Maneuver alertManeuver;
    private int maneuverAlertLevel;

    static Moto2Navigation.Arrow arrow(String name, int exit) {
        if (name.equals("APPROACHING_DESTINATION")) {
            return Moto2Navigation.Arrow.DESTINATION;
        }
        if (name.equals("U_TURN")) {
            return Moto2Navigation.Arrow.U_TURN_LEFT;
        }
        if (name.equals("EXIT_LEFT") || name.equals("KEEP_LEFT")) {
            return Moto2Navigation.Arrow.OFF_RAMP_SLIGHT_LEFT;
        }
        if (name.equals("EXIT_RIGHT") || name.equals("KEEP_RIGHT")) {
            return Moto2Navigation.Arrow.OFF_RAMP_SLIGHT_RIGHT;
        }
        if (name.startsWith("ROUNDABOUT")) {
            if (exit > 0 && exit <= 255) {
                return Moto2Navigation.Arrow.ROUNDABOUT;
            }
            return switch (name) {
                case "ROUNDABOUT_LEFT", "ROUNDABOUT_EXIT_LEFT" -> Moto2Navigation.Arrow.ROUNDABOUT_LEFT;
                case "ROUNDABOUT_RIGHT", "ROUNDABOUT_EXIT_RIGHT" -> Moto2Navigation.Arrow.ROUNDABOUT_RIGHT;
                case "ROUNDABOUT_U", "ROUNDABOUT_EXIT_U" -> Moto2Navigation.Arrow.ROUNDABOUT_U;
                case "ROUNDABOUT_STRAIGHT", "ROUNDABOUT_EXIT_STRAIGHT" -> Moto2Navigation.Arrow.ROUNDABOUT_STRAIGHT;
                default -> Moto2Navigation.Arrow.CLEAR;
            };
        }
        if (name.endsWith("_LEFT")) {
            return Moto2Navigation.Arrow.LEFT;
        }
        if (name.endsWith("_RIGHT")) {
            return Moto2Navigation.Arrow.RIGHT;
        }
        return Moto2Navigation.Arrow.CLEAR;
    }

    static Optional<Moto2Navigation.Instruction> nextInstruction(Moto2Route.Markers routeMarkers,
            long routeLengthMeters, int routeDistanceRemaining) {
        long traveledMeters = routeLengthMeters - routeDistanceRemaining;
        Moto2Route.Maneuver next = routeMarkers.nextManeuver(traveledMeters);
        if (next == null || next.offsetMeters() > routeLengthMeters) {
            return Optional.of(new Moto2Navigation.Instruction(
                    Moto2Navigation.Arrow.CLEAR, routeDistanceRemaining, 0));
        }
        return Optional.of(new Moto2Navigation.Instruction(arrow(next.instruction(), next.exit()),
                next.offsetMeters() - traveledMeters, next.exit()));
    }

    void resetManeuverAlerts() {
        lastAlertInstruction = null;
        alertManeuver = null;
        maneuverAlertLevel = 0;
    }

    int maneuverAlert(Optional<Moto2Navigation.Instruction> current, boolean canAlert,
            Moto2Route.Markers routeMarkers, long routeLengthMeters, int routeDistanceRemaining) {
        if (current.isEmpty() || current.get().arrow() == Moto2Navigation.Arrow.CLEAR
                || current.get().arrow() == Moto2Navigation.Arrow.DESTINATION) {
            return 0;
        }
        Moto2Navigation.Instruction next = current.get();
        Moto2Route.Maneuver anchor = null;
        if (routeMarkers != null && routeDistanceRemaining >= 0) {
            long progress = routeLengthMeters - routeDistanceRemaining;
            Moto2Route.Maneuver turn = routeMarkers.nextManeuver(progress);
            if (turn != null && arrow(turn.instruction(), turn.exit()) == next.arrow()
                    && turn.exit() == next.exit()
                    && Math.abs(turn.offsetMeters() - progress - next.meters()) <= 35) {
                anchor = turn;
            }
        }
        if (lastAlertInstruction == null || next.arrow() != lastAlertInstruction.arrow()
                || next.exit() != lastAlertInstruction.exit()
                || (anchor != null && alertManeuver != null && !anchor.equals(alertManeuver))
                || (anchor == null && next.meters() > lastAlertInstruction.meters() + 35)) {
            resetManeuverAlerts();
        }
        if (anchor != null) {
            alertManeuver = anchor;
        }
        lastAlertInstruction = next;
        int level = next.meters() <= 50 ? 2 : next.meters() <= 200 ? 1 : 0;
        if (canAlert && level > maneuverAlertLevel) {
            maneuverAlertLevel = level;
            return level;
        }
        return 0;
    }

    static double routeProgress(long routeLengthMeters, int routeDistanceRemaining, Moto2Route.Markers routeMarkers,
            int waypointStage, int distanceBeforeWaypoint) {
        if (routeDistanceRemaining < 0 || routeLengthMeters <= 0) {
            return -1;
        }
        long remaining = routeDistanceRemaining;
        int waypointMeters = routeMarkers == null ? -1 : routeMarkers.firstWaypointMeters();
        if (waypointStage == 1) {
            if (waypointMeters < 0 || waypointMeters >= routeLengthMeters) {
                return -1;
            }
            remaining += routeLengthMeters - waypointMeters;
        } else if (waypointStage == 2 && distanceBeforeWaypoint >= 0) {
            if (waypointMeters < 0 || waypointMeters >= routeLengthMeters) {
                return -1;
            }
            // Until the ETA switches to the destination, report the waypoint's position on the route.
            remaining = Math.max(remaining, routeLengthMeters - waypointMeters);
        }
        return Math.max(0, (routeLengthMeters - remaining) / (double) routeLengthMeters);
    }

    static int speedLimit(int allowedSpeed, boolean metric) {
        // The Waze speedometer uses km/h in metric mode and mph otherwise.
        return (int) Math.min(0xffff_ffffL,
                Math.round(Math.max(0, allowedSpeed) * (metric ? 100.0 / 3.6 : 44.704)));
    }

    /** NaN means no valid interval to include in mileage. */
    static double distance(long lastFixMillis, float lastSpeed, long fixMillis, float speed) {
        long intervalMillis = fixMillis - lastFixMillis;
        if (lastFixMillis < 0 || intervalMillis <= 0 || intervalMillis > 5_000
                || !Float.isFinite(lastSpeed) || lastSpeed < 0 || !Float.isFinite(speed) || speed < 0) {
            return Double.NaN;
        }
        return ((double) lastSpeed + speed) * intervalMillis / 2_000;
    }
}
