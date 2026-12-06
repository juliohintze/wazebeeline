import android.Manifest;
import android.app.Activity;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.le.BluetoothLeScanner;
import android.bluetooth.le.ScanCallback;
import android.bluetooth.le.ScanResult;
import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.LayerDrawable;
import android.util.TypedValue;
import android.view.Gravity;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.util.HashSet;
import java.util.Set;

/** Device list embedded in the native Beeline settings page. */
final class Moto2PairingList extends LinearLayout {
    private final Activity activity;
    private final TextView status;
    private final Set<BluetoothDevice> devices = new HashSet<>();
    private final Runnable timeout = () -> finishScan("Nenhum Moto II encontrado. Toque para buscar novamente.");
    private BluetoothLeScanner scanner;
    private ScanCallback callback;
    private boolean requestingPermission;

    Moto2PairingList(Context context, Activity activity) {
        super(context);
        this.activity = activity;
        setOrientation(VERTICAL);
        setPadding(0, dp(30), 0, 0);
        status = addRow("", this::retry);
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        post(this::startScan);
    }

    @Override protected void onDetachedFromWindow() {
        stopScan();
        super.onDetachedFromWindow();
    }

    @Override public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus && requestingPermission) {
            requestingPermission = false;
            if (hasBluetoothPermissions()) {
                startScan();
            }
        }
    }

    private boolean hasBluetoothPermissions() {
        return activity != null
                && activity.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED
                && activity.checkSelfPermission(Manifest.permission.BLUETOOTH_SCAN) == PackageManager.PERMISSION_GRANTED;
    }

    private void retry() {
        if (activity != null && !hasBluetoothPermissions()) {
            requestingPermission = true;
            activity.requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT,
                    Manifest.permission.BLUETOOTH_SCAN}, Moto2Waze.PERMISSION_REQUEST);
        } else {
            startScan();
        }
    }

    private void startScan() {
        if (!isAttachedToWindow() || callback != null) {
            return;
        }
        if (activity == null) {
            showStatus("Busca Bluetooth indisponível.", false);
            return;
        }
        if (!hasBluetoothPermissions()) {
            showStatus("Autorizar acesso ao Bluetooth", true);
            return;
        }
        try {
            var manager = activity.getSystemService(BluetoothManager.class);
            var adapter = manager == null ? null : manager.getAdapter();
            scanner = adapter == null ? null : adapter.getBluetoothLeScanner();
            if (scanner == null) {
                showStatus("Ative o Bluetooth e toque para buscar.", true);
                return;
            }
            for (var device : adapter.getBondedDevices()) {
                addDevice(device, device.getName());
            }
            if (devices.isEmpty()) {
                showStatus("Procurando Moto II…", false);
            }
            callback = new ScanCallback() {
                @Override public void onScanResult(int type, ScanResult result) {
                    if (callback != this) {
                        return;
                    }
                    try {
                        addDevice(result.getDevice(), Moto2Waze.scanName(result));
                    } catch (SecurityException error) {
                        finishScan("Autorize o acesso ao Bluetooth para buscar.");
                    }
                }

                @Override public void onScanFailed(int errorCode) {
                    if (callback == this) {
                        finishScan("Falha na busca Bluetooth. Toque para tentar novamente.");
                    }
                }
            };
            scanner.startScan(callback);
            postDelayed(timeout, 12_000);
        } catch (SecurityException error) {
            finishScan("Autorize o acesso ao Bluetooth para buscar.");
        }
    }

    private void addDevice(BluetoothDevice device, String name) {
        if (Moto2Waze.isMoto2(name) && devices.add(device)) {
            status.setVisibility(GONE);
            addRow(name, () -> Moto2Waze.selectPairingDevice(activity, device, () -> {
                if (isAttachedToWindow() && isShown()) {
                    activity.onBackPressed();
                }
            }));
        }
    }

    private TextView addRow(String text, Runnable action) {
        var context = getContext();
        var row = new TextView(context);
        row.setMinHeight(dp(60));
        row.setPaddingRelative(dp(16), 0, dp(32), 0);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        row.setTextSize(16);
        row.setTextColor(0xff202124);
        row.setText(text);
        var background = new ColorDrawable(Color.WHITE);
        if (getChildCount() > 1) {
            getChildAt(getChildCount() - 1).setBackground(rowBackgroundWithDivider());
        }
        row.setBackground(background);
        var ripple = new TypedValue();
        if (context.getTheme().resolveAttribute(android.R.attr.selectableItemBackground, ripple, true)) {
            row.setForeground(context.getDrawable(ripple.resourceId));
        }
        row.setOnClickListener(view -> action.run());
        row.setFocusable(true);
        addView(row, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT));
        return row;
    }

    private Drawable rowBackgroundWithDivider() {
        var layers = new LayerDrawable(new Drawable[]{
                new ColorDrawable(Color.WHITE), new ColorDrawable(0xffe8eaed)});
        layers.setLayerGravity(1, Gravity.BOTTOM | Gravity.FILL_HORIZONTAL);
        layers.setLayerHeight(1, dp(1));
        layers.setLayerInsetRelative(1, dp(11), 0, 0, 0);
        return layers;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void showStatus(String message, boolean retryable) {
        status.setText(message);
        status.setVisibility(VISIBLE);
        status.setClickable(retryable);
        status.setFocusable(retryable);
    }

    private void finishScan(String message) {
        stopScan();
        if (devices.isEmpty()) {
            showStatus(message, true);
        }
    }

    private void stopScan() {
        removeCallbacks(timeout);
        if (callback != null) {
            try {
                scanner.stopScan(callback);
            } catch (SecurityException ignored) {
                // Bluetooth permission can be revoked during a scan.
            }
            callback = null;
        }
        scanner = null;
    }
}

