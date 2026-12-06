.class public final Lcom/waze/settings/BeelineDevices;
.super Lcom/waze/settings/tree/f;

.method public constructor <init>()V
    .locals 9

    const-string v1, "beeline_devices"
    sget-object v2, Lcom/waze/settings/bj;->j:Lcom/waze/settings/bj;
    const/4 v3, 0x0
    const/4 v4, 0x0
    const/4 v5, 0x0
    sget-object v6, Lcom/waze/settings/tree/c;->a:Lcom/waze/settings/tree/c;
    const/4 v7, 0x0
    const/16 v8, 0x40
    move-object v0, p0
    invoke-direct/range {v0 .. v8}, Lcom/waze/settings/tree/f;-><init>(Ljava/lang/String;Lcom/waze/settings/bj;Ljava/lang/String;Lcom/waze/ui/aa/n;Lcom/waze/ui/aa/n;Lcom/waze/settings/tree/d;Lcom/waze/settings/tree/c/c;I)V
    return-void
.end method

.method protected O(Lcom/waze/settings/cx;)Landroid/view/View;
    .locals 1

    invoke-interface {p1}, Lcom/waze/settings/cx;->g()Landroid/content/Context;
    move-result-object v0
    invoke-static {v0}, LMoto2Waze;->createPairingList(Landroid/content/Context;)Landroid/view/View;
    move-result-object v0
    return-object v0
.end method

