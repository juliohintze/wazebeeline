import android.os.Handler;
import android.view.LayoutInflater;
import android.view.View;
import android.view.inspector.WindowInspector;
import android.widget.LinearLayout;
import android.widget.TextView;

/** The ETA panel can be recreated in a separate window while a trip is active. */
final class Moto2PauseButton implements Runnable {
    private final Handler main;
    private View button;
    private TextView label;
    private static Moto2PauseButton current;

    private Moto2PauseButton(Handler main) {
        this.main = main;
    }

    static void start(Handler main) {
        current = new Moto2PauseButton(main);
        main.post(current);
    }

    static void stop(Handler main) {
        if (current == null) return;
        main.removeCallbacks(current);
        if (current.button != null && current.button.getParent() instanceof LinearLayout row) {
            row.removeView(current.button);
        }
        current = null;
    }

    @Override public void run() {
        if (button == null || !button.isAttachedToWindow()) {
            button = null;
            for (View root : WindowInspector.getGlobalWindowViews()) {
                if (root.getHandler() == null || root.getHandler().getLooper() != main.getLooper()) continue;
                var resources = root.getResources();
                View stop = root.findViewById(resources.getIdentifier("btnStopNav", "id", "com.waze"));
                if (stop == null || !(stop.getParent() instanceof LinearLayout row)) continue;
                View go = row.findViewById(resources.getIdentifier("btnGo", "id", "com.waze"));
                if (go == null || row.indexOfChild(go) != row.indexOfChild(stop) + 1) continue;
                add(row, stop, go);
                break;
            }
        }
        main.postDelayed(this, button == null ? 250 : 500);
    }

    private void add(LinearLayout row, View stop, View go) {
        // Inflate a second native stop button so typography, inset, shadow and press
        // animation follow the active orientation and theme.
        int layout = row.getResources().getIdentifier("eta_control_panel_layout", "layout", "com.waze");
        if (layout == 0) return;
        View panel = LayoutInflater.from(row.getContext()).inflate(layout, row, false);
        View copy = panel.findViewById(stop.getId());
        if (copy == null || !(copy.getParent() instanceof LinearLayout source)) return;
        View text = copy.findViewById(row.getResources().getIdentifier("lblStopNav", "id", "com.waze"));
        if (!(text instanceof TextView nativeLabel)) return;
        source.removeView(copy);
        copy.setId(View.NO_ID);
        nativeLabel.setId(View.NO_ID);
        button = copy;
        label = nativeLabel;
        button.setOnClickListener(v -> Moto2Waze.setTripPaused(!Moto2Waze.isTripPaused()));
        render();
        var params = new LinearLayout.LayoutParams((LinearLayout.LayoutParams) stop.getLayoutParams());
        params.width = 0;
        params.weight = 1;
        row.addView(button, row.indexOfChild(go), params);
    }

    static void refresh() {
        if (current != null && current.button != null) current.render();
    }

    private void render() {
        boolean paused = Moto2Waze.isTripPaused();
        label.setText((paused ? Moto2Strings.Text.RESUME : Moto2Strings.Text.PAUSE).get());
        try {
            // OvalButton.t sets the shadow tint and q sets the fill on Waze 5.30.
            button.getClass().getMethod("t", int.class).invoke(button, paused ? 0xff208c27 : 0xffd36500);
            button.getClass().getMethod("q", int.class).invoke(button, paused ? 0xff2ab332 : 0xffff830c);
        } catch (ReflectiveOperationException e) {
            android.util.Log.w("Moto2Pause", "Unable to tint Waze button", e);
        }
    }
}
