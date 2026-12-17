.class public final Lcom/waze/settings/TpmsContent;
.super Lcom/waze/settings/tree/f;
.implements LMoto2Tpms$Rows;

.field private final code:Ljava/lang/String;
.field private final refresh:Ljava/lang/Runnable;

.method public constructor <init>(Ljava/lang/String;Ljava/lang/Runnable;)V
    .locals 9
    move-object v0, p0
    const-string v1, "tpms_content"
    sget-object v2, Lcom/waze/settings/bi;->j:Lcom/waze/settings/bi;
    const/4 v3, 0x0
    const/4 v4, 0x0
    const/4 v5, 0x0
    sget-object v6, Lcom/waze/settings/tree/c;->a:Lcom/waze/settings/tree/c;
    const/4 v7, 0x0
    const/16 v8, 0x40
    invoke-direct/range {v0 .. v8}, Lcom/waze/settings/tree/f;-><init>(Ljava/lang/String;Lcom/waze/settings/bi;Ljava/lang/String;Lcom/waze/ui/aa/n;Lcom/waze/ui/aa/n;Lcom/waze/settings/tree/d;Lcom/waze/settings/tree/c/c;I)V
    iput-object p1, p0, Lcom/waze/settings/TpmsContent;->code:Ljava/lang/String;
    iput-object p2, p0, Lcom/waze/settings/TpmsContent;->refresh:Ljava/lang/Runnable;
    return-void
.end method

.method protected O(Lcom/waze/settings/cv;)Landroid/view/View;
    .locals 3
    invoke-interface {p1}, Lcom/waze/settings/cv;->i()Landroid/content/Context;
    move-result-object v0
    iget-object v1, p0, Lcom/waze/settings/TpmsContent;->code:Ljava/lang/String;
    iget-object v2, p0, Lcom/waze/settings/TpmsContent;->refresh:Ljava/lang/Runnable;
    invoke-static {v0, v1, v2, p0}, LMoto2Waze;->createTpmsContent(Landroid/content/Context;Ljava/lang/String;Ljava/lang/Runnable;LMoto2Tpms$Rows;)Landroid/view/View;
    move-result-object v0
    invoke-virtual {p0}, Lcom/waze/settings/tree/f;->s()Ljava/lang/String;
    move-result-object v1
    invoke-virtual {v0, v1}, Landroid/view/View;->setTag(Ljava/lang/Object;)V
    return-object v0
.end method

.method public create(Landroid/content/Context;Ljava/lang/String;)Landroid/view/View;
    .locals 2
    new-instance v0, Lcom/waze/settings/tree/views/WazeSettingsView;
    invoke-direct {v0, p1}, Lcom/waze/settings/tree/views/WazeSettingsView;-><init>(Landroid/content/Context;)V
    invoke-virtual {v0, p2}, Lcom/waze/settings/tree/views/WazeSettingsView;->A(Ljava/lang/String;)V
    const/4 v1, 0x0
    invoke-virtual {v0, v1}, Lcom/waze/settings/tree/views/WazeSettingsView;->K(I)V
    invoke-virtual {v0, v1}, Lcom/waze/settings/tree/views/WazeSettingsView;->B(I)V
    return-object v0
.end method

.method public subtitle(Landroid/view/View;Ljava/lang/String;)V
    .locals 0
    check-cast p1, Lcom/waze/settings/tree/views/WazeSettingsView;
    invoke-virtual {p1, p2}, Lcom/waze/settings/tree/views/WazeSettingsView;->P(Ljava/lang/String;)V
    return-void
.end method
