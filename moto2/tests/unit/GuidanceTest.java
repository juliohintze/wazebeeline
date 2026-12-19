import java.util.Optional;
import org.junit.Test;
import static org.junit.Assert.*;

public class GuidanceTest {
    private final Moto2Guidance guidance = new Moto2Guidance();
    private final Moto2Route.Markers markers = new Moto2Route.Markers();

    @Test public void NAV02_turnsAndRamps() {
        for (String side : new String[]{"LEFT", "RIGHT"}) {
            for (String prefix : new String[]{"TURN_", "SHARP_", "SLIGHT_"}) {
                assertEquals(side, Moto2Guidance.arrow(prefix + side, 0).name());
            }
            for (String prefix : new String[]{"EXIT_", "KEEP_"}) {
                assertEquals("OFF_RAMP_SLIGHT_" + side, Moto2Guidance.arrow(prefix + side, 0).name());
            }
        }
        assertEquals("U_TURN_LEFT", Moto2Guidance.arrow("U_TURN", 0).name());
        assertEquals("CLEAR", Moto2Guidance.arrow("UNRECOGNIZED", 0).name());
    }

    @Test public void NAV02_roundaboutTakesPrecedenceOverDirection() {
        for (int exit : new int[]{-1, 0, 1, 3, 255, 256}) {
            boolean numbered = exit >= 1 && exit <= 255;
            for (String direction : new String[]{"LEFT", "RIGHT", "U", "STRAIGHT"}) {
                for (String prefix : new String[]{"ROUNDABOUT_", "ROUNDABOUT_EXIT_"}) {
                    assertEquals(numbered ? "ROUNDABOUT" : "ROUNDABOUT_" + direction,
                            Moto2Guidance.arrow(prefix + direction, exit).name());
                }
            }
            for (String generic : new String[]{"ROUNDABOUT_ENTER", "ROUNDABOUT_EXIT"}) {
                assertEquals(numbered ? "ROUNDABOUT" : "CLEAR", Moto2Guidance.arrow(generic, exit).name());
            }
        }
        assertThrows(IllegalArgumentException.class,
                () -> new Moto2Navigation.Instruction(Moto2Navigation.Arrow.ROUNDABOUT, 1, 256));
    }

    @Test public void NAV02_directionalRoundaboutFromRoute() {
        markers.addSegment(139, "ROUNDABOUT_RIGHT", 0);
        assertEquals(new Moto2Navigation.Instruction(Moto2Navigation.Arrow.ROUNDABOUT_RIGHT, 139, 0),
                Moto2Guidance.nextInstruction(markers, 300, 300).orElseThrow());
        assertEquals(Moto2Navigation.Arrow.CLEAR, Moto2Guidance.arrow("ROUNDABOUT_UNKNOWN_LEFT", 0));
    }

    @Test public void NAV03_straightLooksAheadAndClearsAfterLastTurn() {
        markers.addSegment(100, "CONTINUE_STRAIGHT", 0);
        markers.addSegment(200, "TURN_RIGHT", 0);
        markers.addSegment(400, "ROUNDABOUT_ENTER", 3);
        assertEquals(new Moto2Navigation.Instruction(Moto2Navigation.Arrow.RIGHT, 100, 0),
                Moto2Guidance.nextInstruction(markers, 1000, 800).orElseThrow());
        assertEquals(new Moto2Navigation.Instruction(Moto2Navigation.Arrow.ROUNDABOUT, 399, 3),
                Moto2Guidance.nextInstruction(markers, 1000, 699).orElseThrow());
        assertEquals(new Moto2Navigation.Instruction(Moto2Navigation.Arrow.CLEAR, 299, 0),
                Moto2Guidance.nextInstruction(markers, 1000, 299).orElseThrow());
    }

    @Test public void NAV03_explicitArrivalIsDistinctFromIntermediateStop() {
        assertEquals(Moto2Navigation.Arrow.DESTINATION, Moto2Guidance.arrow("APPROACHING_DESTINATION", 0));
        assertEquals(Moto2Navigation.Arrow.CLEAR, Moto2Guidance.arrow("APPROACHING_STOP_POINT", 0));
    }

    @Test public void NAV03_onlyExplicitArrivalShowsDestinationWithoutTurnAlerts() {
        markers.addSegment(500, "CONTINUE_STRAIGHT", 0);
        for (int meters : new int[]{150, 30, 0}) {
            assertEquals(new Moto2Navigation.Instruction(Moto2Navigation.Arrow.CLEAR, meters, 0),
                    Moto2Guidance.nextInstruction(markers, 500, meters).orElseThrow());
            var current = Optional.of(new Moto2Navigation.Instruction(
                    Moto2Guidance.arrow("APPROACHING_DESTINATION", 0), meters, 0));
            assertEquals(new Moto2Navigation.Instruction(Moto2Navigation.Arrow.DESTINATION, meters, 0),
                    current.orElseThrow());
            assertEquals(0, guidance.maneuverAlert(current, true, markers, 500, meters));
        }
    }

    private int alert(int meters, boolean allowed, int remaining) {
        var turn = new Moto2Navigation.Instruction(Moto2Navigation.Arrow.LEFT, meters, 0);
        return guidance.maneuverAlert(Optional.of(turn), allowed, markers, 1000, remaining);
    }

    @Test public void ALT01_thresholdsAndSuppressionDoNotConsumePendingAlert() {
        assertEquals(0, alert(201, true, -1));
        assertEquals(0, alert(200, false, -1));
        assertEquals(1, alert(200, true, -1));
        assertEquals(0, alert(51, true, -1));
        assertEquals(2, alert(50, true, -1));
        assertEquals(0, alert(49, true, -1));
        assertEquals(0, alert(55, true, -1));
        guidance.resetManeuverAlerts();
        assertEquals(2, alert(49, true, -1));
    }

    @Test public void ALT01_twoIdenticalCloseTurnsUseSeparateAnchors() {
        markers.addSegment(100, "TURN_LEFT", 0);
        markers.addSegment(30, "TURN_LEFT", 0);
        assertEquals(2, alert(10, true, 910));
        assertEquals(2, alert(29, true, 899));
        assertEquals(0, alert(20, true, 890));
    }

    @Test public void ALT01_unanchoredDistanceMustIncreaseByMoreThan35() {
        assertEquals(1, alert(100, true, -1));
        assertEquals(0, alert(135, true, -1));
        assertEquals(1, alert(171, true, -1));
    }

    @Test public void NAV04_invalidAndNormalRouteProgress() {
        assertEquals(-1, Moto2Guidance.routeProgress(0, 0, null, 0, -1), 0);
        assertEquals(-1, Moto2Guidance.routeProgress(100, -1, null, 0, -1), 0);
        assertEquals(.5, Moto2Guidance.routeProgress(100, 50, null, 0, -1), 0);
        assertEquals(1, Moto2Guidance.routeProgress(100, 0, null, 0, -1), 0);
    }

    @Test public void NAV05_waypointHoldsProgressUntilDestinationEta() {
        assertEquals(-1, Moto2Guidance.routeProgress(1000, 100, markers, 1, -1), 0);
        markers.addWaypointDistance(400);
        assertEquals(.3, Moto2Guidance.routeProgress(1000, 100, markers, 1, -1), 0);
        assertEquals(.4, Moto2Guidance.routeProgress(1000, 0, markers, 2, 0), 0);
        assertEquals(.6, Moto2Guidance.routeProgress(1000, 400, markers, 2, -1), 0);
    }

    @Test public void NAV07_metricAndImperialLimits() {
        assertEquals(1000, Moto2Guidance.speedLimit(36, true));
        assertEquals(2682, Moto2Guidance.speedLimit(60, false));
        assertEquals(0, Moto2Guidance.speedLimit(-1, false));
    }

    @Test public void VIA01_averageOfSpeedsAndInvalidIntervals() {
        assertEquals(50, Moto2Guidance.distance(0, 5, 5000, 15), 0);
        assertEquals(0, Moto2Guidance.distance(0, 0, 1000, 0), 0);
        for (long time : new long[]{999, 1000, 6001}) {
            assertTrue(Double.isNaN(Moto2Guidance.distance(1000, 10, time, 10)));
        }
        for (float bad : new float[]{Float.NaN, Float.POSITIVE_INFINITY, -1}) {
            assertTrue(Double.isNaN(Moto2Guidance.distance(0, bad, 1000, 10)));
            assertTrue(Double.isNaN(Moto2Guidance.distance(0, 10, 1000, bad)));
        }
        assertTrue(Double.isNaN(Moto2Guidance.distance(-1, 0, 500, 10)));
    }
}
