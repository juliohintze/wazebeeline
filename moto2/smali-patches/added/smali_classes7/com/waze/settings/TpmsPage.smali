.class public final Lcom/waze/settings/TpmsPage;
.super Lcom/waze/settings/tree/d/o;
.implements Ljava/lang/Runnable;

.method private constructor <init>(Ljava/lang/String;Ljava/lang/String;Lcom/waze/settings/tree/d;)V
    .locals 7
    move-object v0, p0
    move-object v1, p1
    move-object v2, p1
    invoke-static {p2}, Lcom/waze/ui/t/h;->f(Ljava/lang/String;)Lcom/waze/ui/aa/n;
    move-result-object v3
    move-object v4, p3
    sget-object v5, Lcom/waze/settings/bj;->a:Lcom/waze/settings/bj;
    invoke-static {}, Ljava/util/Collections;->emptyList()Ljava/util/List;
    move-result-object v6
    invoke-direct/range {v0 .. v6}, Lcom/waze/settings/tree/d/o;-><init>(Ljava/lang/String;Ljava/lang/String;Lcom/waze/ui/aa/n;Lcom/waze/settings/tree/d;Lcom/waze/settings/bj;Ljava/util/List;)V
    return-void
.end method

.method public static root()Lcom/waze/settings/TpmsPage;
    .locals 4
    new-instance v0, Lcom/waze/settings/TpmsPage;
    const-string v1, "tpms"
    const-string v2, "Spedal TPMS"
    invoke-static {}, LMoto2Settings;->tpmsIcon()Landroid/graphics/drawable/Drawable;
    move-result-object v3
    invoke-static {v3}, Lcom/waze/reports_v2/presentation/a/g;->m(Landroid/graphics/drawable/Drawable;)Lcom/waze/settings/tree/d;
    move-result-object v3
    invoke-direct {v0, v1, v2, v3}, Lcom/waze/settings/TpmsPage;-><init>(Ljava/lang/String;Ljava/lang/String;Lcom/waze/settings/tree/d;)V
    invoke-virtual {v0}, Lcom/waze/settings/TpmsPage;->run()V
    return-object v0
.end method

# Refresh the root after a device is added, renamed or removed.
.method public run()V
    .locals 11
    new-instance v0, Ljava/util/ArrayList;
    invoke-direct {v0}, Ljava/util/ArrayList;-><init>()V
    new-instance v1, Lcom/waze/settings/TpmsContent;
    const/4 v2, 0x0
    invoke-direct {v1, v2, p0}, Lcom/waze/settings/TpmsContent;-><init>(Ljava/lang/String;Ljava/lang/Runnable;)V
    invoke-virtual {v0, v1}, Ljava/util/ArrayList;->add(Ljava/lang/Object;)Z

    invoke-static {}, Lcom/waze/ll;->a()Landroid/content/Context;
    move-result-object v1
    invoke-static {v1}, LMoto2Tpms;->codes(Landroid/content/Context;)[Ljava/lang/String;
    move-result-object v2
    array-length v3, v2
    const/4 v4, 0x0
    :devices
    if-ge v4, v3, :publish
    aget-object v5, v2, v4
    invoke-static {v1, v5}, LMoto2Tpms;->name(Landroid/content/Context;Ljava/lang/String;)Ljava/lang/String;
    move-result-object v6
    const-string v7, "tpms_device_"
    invoke-virtual {v7, v5}, Ljava/lang/String;->concat(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v7
    sget-object v8, Lcom/waze/settings/tree/c;->a:Lcom/waze/settings/tree/c;
    new-instance v9, Lcom/waze/settings/TpmsPage;
    invoke-direct {v9, v7, v6, v8}, Lcom/waze/settings/TpmsPage;-><init>(Ljava/lang/String;Ljava/lang/String;Lcom/waze/settings/tree/d;)V
    new-instance v10, Lcom/waze/settings/TpmsContent;
    invoke-direct {v10, v5, p0}, Lcom/waze/settings/TpmsContent;-><init>(Ljava/lang/String;Ljava/lang/Runnable;)V
    invoke-static {v10}, Ljava/util/Collections;->singletonList(Ljava/lang/Object;)Ljava/util/List;
    move-result-object v10
    invoke-virtual {v9, v10}, Lcom/waze/settings/tree/g;->B(Ljava/util/List;)V
    invoke-virtual {v0, v9}, Ljava/util/ArrayList;->add(Ljava/lang/Object;)Z
    add-int/lit8 v4, v4, 0x1
    goto :devices

    :publish
    invoke-virtual {p0, v0}, Lcom/waze/settings/tree/g;->B(Ljava/util/List;)V
    return-void
.end method
