.class public final Lcom/waze/settings/BeelineDevicePage;
.super Lcom/waze/settings/tree/d/o;
.implements Ljava/lang/Runnable;

.field private summaryView:Ljava/lang/ref/WeakReference;

.method public constructor <init>()V
    .locals 7

    move-object v0, p0
    const-string v1, "beeline_connected_device"
    const-string v2, "BEELINE_CONNECTED_DEVICE"
    const-string v3, "CONNECTED_DEVICE"
    invoke-static {v3}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v3
    invoke-static {v3}, Lcom/waze/ui/ab/b;->d(Ljava/lang/String;)Lcom/waze/ui/aa/n;
    move-result-object v3
    sget-object v4, Lcom/waze/settings/tree/c;->a:Lcom/waze/settings/tree/c;
    sget-object v5, Lcom/waze/settings/bj;->a:Lcom/waze/settings/bj;
    invoke-static {}, Ljava/util/Collections;->emptyList()Ljava/util/List;
    move-result-object v6
    invoke-direct/range {v0 .. v6}, Lcom/waze/settings/tree/d/o;-><init>(Ljava/lang/String;Ljava/lang/String;Lcom/waze/ui/aa/n;Lcom/waze/settings/tree/d;Lcom/waze/settings/bj;Ljava/util/List;)V
    return-void
.end method

.method protected O(Lcom/waze/settings/cx;)Landroid/view/View;
    .locals 2

    invoke-super {p0, p1}, Lcom/waze/settings/tree/d/o;->O(Lcom/waze/settings/cx;)Landroid/view/View;
    move-result-object v0
    new-instance v1, Ljava/lang/ref/WeakReference;
    invoke-direct {v1, v0}, Ljava/lang/ref/WeakReference;-><init>(Ljava/lang/Object;)V
    iput-object v1, p0, Lcom/waze/settings/BeelineDevicePage;->summaryView:Ljava/lang/ref/WeakReference;
    invoke-static {p0}, LMoto2Waze;->observeBeeline(Ljava/lang/Runnable;)V
    return-object v0
.end method

.method public h(Lcom/waze/settings/cx;)V
    .locals 0
    invoke-static {p0}, LMoto2Waze;->observeBeeline(Ljava/lang/Runnable;)V
    return-void
.end method

.method public run()V
    .locals 6

    iget-object v0, p0, Lcom/waze/settings/BeelineDevicePage;->summaryView:Ljava/lang/ref/WeakReference;
    if-eqz v0, :details
    invoke-virtual {v0}, Ljava/lang/ref/Reference;->get()Ljava/lang/Object;
    move-result-object v0
    if-eqz v0, :details
    check-cast v0, Lcom/waze/settings/tree/views/WazeSettingsView;
    invoke-static {}, LMoto2Waze;->connectedBeelineSummary()Ljava/lang/String;
    move-result-object v1
    invoke-virtual {v0, v1}, Lcom/waze/settings/tree/views/WazeSettingsView;->P(Ljava/lang/String;)V

    :details
    new-instance v0, Lcom/waze/settings/BeelineDeviceRow;
    const-string v3, "beeline_hardware_version"
    const-string v4, "HARDWARE_VERSION"
    invoke-static {v4}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v4
    invoke-static {}, LMoto2Waze;->beelineHardwareVersion()Ljava/lang/String;
    move-result-object v5
    if-nez v5, :hardware
    const-string v5, "UNAVAILABLE"
    invoke-static {v5}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v5
    :hardware
    invoke-direct {v0, v3, v4, v5}, Lcom/waze/settings/BeelineDeviceRow;-><init>(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V

    new-instance v1, Lcom/waze/settings/BeelineDeviceRow;
    const-string v3, "beeline_firmware_version"
    const-string v4, "FIRMWARE_VERSION"
    invoke-static {v4}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v4
    invoke-static {}, LMoto2Waze;->beelineFirmwareVersion()Ljava/lang/String;
    move-result-object v5
    if-nez v5, :firmware
    const-string v5, "UNAVAILABLE"
    invoke-static {v5}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v5
    :firmware
    invoke-direct {v1, v3, v4, v5}, Lcom/waze/settings/BeelineDeviceRow;-><init>(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V

    new-instance v2, Lcom/waze/settings/BeelineDeviceRow;
    const-string v3, "beeline_disconnect"
    const-string v4, "DISCONNECT"
    invoke-static {v4}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v4
    const/4 v5, 0x0
    invoke-direct {v2, v3, v4, v5}, Lcom/waze/settings/BeelineDeviceRow;-><init>(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)V

    filled-new-array {v0, v1, v2}, [Lcom/waze/settings/tree/f;
    move-result-object v0
    invoke-static {v0}, Ljava/util/Arrays;->asList([Ljava/lang/Object;)Ljava/util/List;
    move-result-object v0
    invoke-virtual {p0, v0}, Lcom/waze/settings/tree/g;->B(Ljava/util/List;)V
    return-void
.end method
