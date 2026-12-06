.class public final Lcom/waze/settings/BeelinePage;
.super Lcom/waze/settings/tree/d/o;
.implements Ljava/lang/Runnable;

.field private final defaultRows:Ljava/util/List;
.field private final devicePage:Lcom/waze/settings/BeelineDevicePage;

.method public constructor <init>(Ljava/lang/String;Ljava/lang/String;Lcom/waze/ui/aa/n;Lcom/waze/settings/tree/d;Lcom/waze/settings/bj;Ljava/util/List;)V
    .locals 1

    invoke-direct/range {p0 .. p6}, Lcom/waze/settings/tree/d/o;-><init>(Ljava/lang/String;Ljava/lang/String;Lcom/waze/ui/aa/n;Lcom/waze/settings/tree/d;Lcom/waze/settings/bj;Ljava/util/List;)V
    iput-object p6, p0, Lcom/waze/settings/BeelinePage;->defaultRows:Ljava/util/List;
    new-instance v0, Lcom/waze/settings/BeelineDevicePage;
    invoke-direct {v0}, Lcom/waze/settings/BeelineDevicePage;-><init>()V
    iput-object v0, p0, Lcom/waze/settings/BeelinePage;->devicePage:Lcom/waze/settings/BeelineDevicePage;
    return-void
.end method

.method public h(Lcom/waze/settings/cx;)V
    .locals 0
    invoke-static {p0}, LMoto2Waze;->observeBeeline(Ljava/lang/Runnable;)V
    return-void
.end method

.method public run()V
    .locals 4

    iget-object v1, p0, Lcom/waze/settings/BeelinePage;->defaultRows:Ljava/util/List;
    invoke-static {}, LMoto2Waze;->isBeelineConnected()Z
    move-result v0
    if-eqz v0, :disconnected
    iget-object v2, p0, Lcom/waze/settings/BeelinePage;->devicePage:Lcom/waze/settings/BeelineDevicePage;
    goto :replace

    :disconnected
    invoke-static {}, Lcom/waze/ls;->a()Landroid/content/Context;
    move-result-object v0
    invoke-static {v0}, LMoto2Waze;->disconnectedPairedDevice(Landroid/content/Context;)Landroid/bluetooth/BluetoothDevice;
    move-result-object v0
    if-eqz v0, :publish

    new-instance v2, Lcom/waze/settings/BeelinePairedDevice;
    invoke-direct {v2, v0}, Lcom/waze/settings/BeelinePairedDevice;-><init>(Landroid/bluetooth/BluetoothDevice;)V
    :replace
    new-instance v0, Ljava/util/ArrayList;
    invoke-direct {v0, v1}, Ljava/util/ArrayList;-><init>(Ljava/util/Collection;)V
    const/4 v3, 0x0
    invoke-virtual {v0, v3, v2}, Ljava/util/ArrayList;->set(ILjava/lang/Object;)Ljava/lang/Object;
    move-object v1, v0

    :publish
    invoke-virtual {p0, v1}, Lcom/waze/settings/tree/g;->B(Ljava/util/List;)V
    return-void
.end method
