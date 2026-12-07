.class public final Lcom/waze/settings/BeelinePairedDevice;
.super Lcom/waze/settings/tree/f;

.field private final device:Landroid/bluetooth/BluetoothDevice;

.method public constructor <init>(Landroid/bluetooth/BluetoothDevice;)V
    .locals 9

    move-object v0, p0
    const-string v1, "paired_beeline_device"
    sget-object v2, Lcom/waze/settings/bj;->a:Lcom/waze/settings/bj;
    const/4 v3, 0x0
    invoke-static {p1}, LMoto2Waze;->pairedDeviceConnectionTitle(Landroid/bluetooth/BluetoothDevice;)Ljava/lang/String;
    move-result-object v4
    invoke-static {v4}, Lcom/waze/ui/ab/b;->d(Ljava/lang/String;)Lcom/waze/ui/aa/n;
    move-result-object v4
    const/4 v5, 0x0
    sget-object v6, Lcom/waze/settings/tree/c;->a:Lcom/waze/settings/tree/c;
    const/4 v7, 0x0
    const/16 v8, 0x40
    invoke-direct/range {v0 .. v8}, Lcom/waze/settings/tree/f;-><init>(Ljava/lang/String;Lcom/waze/settings/bj;Ljava/lang/String;Lcom/waze/ui/aa/n;Lcom/waze/ui/aa/n;Lcom/waze/settings/tree/d;Lcom/waze/settings/tree/c/c;I)V
    iput-object p1, p0, Lcom/waze/settings/BeelinePairedDevice;->device:Landroid/bluetooth/BluetoothDevice;
    return-void
.end method

.method protected O(Lcom/waze/settings/cx;)Landroid/view/View;
    .locals 3

    invoke-interface {p1}, Lcom/waze/settings/cx;->g()Landroid/content/Context;
    move-result-object v0
    new-instance v1, Lcom/waze/settings/tree/views/WazeSettingsView;
    invoke-direct {v1, v0}, Lcom/waze/settings/tree/views/WazeSettingsView;-><init>(Landroid/content/Context;)V

    invoke-virtual {p0}, Lcom/waze/settings/tree/f;->t()Ljava/lang/String;
    move-result-object v2
    invoke-virtual {v1, v2}, Lcom/waze/settings/tree/views/WazeSettingsView;->A(Ljava/lang/String;)V
    const/4 v2, 0x0
    invoke-virtual {v1, v2}, Lcom/waze/settings/tree/views/WazeSettingsView;->K(I)V
    invoke-virtual {v1, v2}, Lcom/waze/settings/tree/views/WazeSettingsView;->B(I)V
    iget-object v2, p0, Lcom/waze/settings/BeelinePairedDevice;->device:Landroid/bluetooth/BluetoothDevice;
    invoke-static {v2}, LMoto2Waze;->isConnectingPairedDevice(Landroid/bluetooth/BluetoothDevice;)Z
    move-result v0
    if-eqz v0, :bind
    const-string v0, "CONNECTING"
    invoke-static {v0}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v0
    invoke-virtual {v1, v0}, Lcom/waze/settings/tree/views/WazeSettingsView;->P(Ljava/lang/String;)V
    :bind
    invoke-static {v1, v2}, LMoto2Waze;->bindPairedDeviceConnection(Landroid/view/View;Landroid/bluetooth/BluetoothDevice;)V
    invoke-virtual {p0}, Lcom/waze/settings/tree/f;->s()Ljava/lang/String;
    move-result-object v2
    invoke-virtual {v1, v2}, Landroid/view/View;->setTag(Ljava/lang/Object;)V
    return-object v1
.end method
