.class public final Lcom/waze/settings/BeelineSetting;
.super Ljava/lang/Object;
.implements Lcom/waze/settings/tree/c/b;

.field private final key:Ljava/lang/String;

.method private constructor <init>(Ljava/lang/String;)V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, Lcom/waze/settings/BeelineSetting;->key:Ljava/lang/String;
    return-void
.end method

.method private static toggle(Ljava/lang/String;Ljava/lang/String;)Lcom/waze/settings/tree/f;
    .locals 3
    new-instance v0, Lcom/waze/settings/BeelineSetting;
    invoke-direct {v0, p0}, Lcom/waze/settings/BeelineSetting;-><init>(Ljava/lang/String;)V
    new-instance v1, Lcom/waze/settings/tree/d/t;
    const/4 v2, 0x0
    invoke-direct {v1, p0, p1, v2, v0}, Lcom/waze/settings/tree/d/t;-><init>(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Lcom/waze/settings/tree/c/b;)V
    return-object v1
.end method

.method public static insertPage(Ljava/util/List;)Ljava/util/List;
    .locals 7
    const-string v0, "auto_connect"
    const-string v1, "AUTO_CONNECT"
    invoke-static {v1}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v1
    invoke-static {v0, v1}, Lcom/waze/settings/BeelineSetting;->toggle(Ljava/lang/String;Ljava/lang/String;)Lcom/waze/settings/tree/f;
    move-result-object v0

    const-string v1, "show_speed_limit"
    const-string v2, "SHOW_SPEED_LIMIT"
    invoke-static {v2}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v2
    invoke-static {v1, v2}, Lcom/waze/settings/BeelineSetting;->toggle(Ljava/lang/String;Ljava/lang/String;)Lcom/waze/settings/tree/f;
    move-result-object v1

    invoke-static {}, Lcom/waze/settings/BeelineSetting;->pairingPage()Lcom/waze/settings/tree/f;
    move-result-object v2

    const-string v3, "show_clock"
    const-string v6, "SHOW_CLOCK"
    invoke-static {v6}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v6
    invoke-static {v3, v6}, Lcom/waze/settings/BeelineSetting;->toggle(Ljava/lang/String;Ljava/lang/String;)Lcom/waze/settings/tree/f;
    move-result-object v3

    const-string v4, "show_street"
    const-string v6, "SHOW_STREET"
    invoke-static {v6}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v6
    invoke-static {v4, v6}, Lcom/waze/settings/BeelineSetting;->toggle(Ljava/lang/String;Ljava/lang/String;)Lcom/waze/settings/tree/f;
    move-result-object v4

    const-string v5, "show_pressure"
    const-string v6, "SHOW_PRESSURE"
    invoke-static {v6}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v6
    invoke-static {v5, v6}, Lcom/waze/settings/BeelineSetting;->toggle(Ljava/lang/String;Ljava/lang/String;)Lcom/waze/settings/tree/f;
    move-result-object v5

    move-object v6, v2
    move-object v2, v1
    move-object v1, v0
    move-object v0, v6
    filled-new-array/range {v0 .. v5}, [Lcom/waze/settings/tree/f;
    move-result-object v0
    invoke-static {v0}, Lg/a/i;->l([Ljava/lang/Object;)Ljava/util/List;
    move-result-object v6

    new-instance v0, Lcom/waze/settings/BeelinePage;
    const-string v1, "beeline"
    const-string v2, "BEELINE_SETTINGS"
    const-string v3, "Beeline"
    invoke-static {v3}, Lcom/waze/ui/t/h;->f(Ljava/lang/String;)Lcom/waze/ui/aa/n;
    move-result-object v3
    invoke-static {}, LMoto2Settings;->icon()Landroid/graphics/drawable/Drawable;
    move-result-object v4
    invoke-static {v4}, Lcom/waze/reports_v2/presentation/a/g;->m(Landroid/graphics/drawable/Drawable;)Lcom/waze/settings/tree/d;
    move-result-object v4
    sget-object v5, Lcom/waze/settings/bj;->a:Lcom/waze/settings/bj;
    invoke-direct/range {v0 .. v6}, Lcom/waze/settings/BeelinePage;-><init>(Ljava/lang/String;Ljava/lang/String;Lcom/waze/ui/aa/n;Lcom/waze/settings/tree/d;Lcom/waze/settings/bj;Ljava/util/List;)V

    new-instance v1, Ljava/util/ArrayList;
    invoke-direct {v1, p0}, Ljava/util/ArrayList;-><init>(Ljava/util/Collection;)V
    # Insert after General, Map display and Voice and sound.
    const/4 v2, 0x3
    invoke-virtual {v1, v2, v0}, Ljava/util/ArrayList;->add(ILjava/lang/Object;)V
    invoke-static {}, Lcom/waze/settings/TpmsPage;->root()Lcom/waze/settings/TpmsPage;
    move-result-object v0
    const/4 v2, 0x4
    invoke-virtual {v1, v2, v0}, Ljava/util/ArrayList;->add(ILjava/lang/Object;)V
    return-object v1
.end method

.method public Q()Z
    .locals 1
    invoke-static {}, Lcom/waze/ll;->a()Landroid/content/Context;
    move-result-object v0
    iget-object p0, p0, Lcom/waze/settings/BeelineSetting;->key:Ljava/lang/String;
    invoke-static {v0, p0}, LMoto2Settings;->read(Landroid/content/Context;Ljava/lang/String;)Z
    move-result v0
    return v0
.end method

.method public R(Landroid/view/View;Z)V
    .locals 0
    invoke-virtual {p1}, Landroid/view/View;->getContext()Landroid/content/Context;
    move-result-object p1
    iget-object p0, p0, Lcom/waze/settings/BeelineSetting;->key:Ljava/lang/String;
    invoke-static {p1, p0, p2}, LMoto2Settings;->write(Landroid/content/Context;Ljava/lang/String;Z)V
    return-void
.end method

.method public S(Landroid/view/View;Z)Z
    .locals 1
    const/4 v0, 0x1
    return v0
.end method

.method private static pairingPage()Lcom/waze/settings/tree/f;
    .locals 7

    new-instance v0, Lcom/waze/settings/tree/d/o;
    const-string v1, "pair_beeline"
    const-string v2, "BEELINE_PAIR_DEVICE"
    const-string v3, "PAIR_DEVICE"
    invoke-static {v3}, LMoto2Waze;->beelineText(Ljava/lang/String;)Ljava/lang/String;
    move-result-object v3
    invoke-static {v3}, Lcom/waze/ui/t/h;->f(Ljava/lang/String;)Lcom/waze/ui/aa/n;
    move-result-object v3
    sget-object v4, Lcom/waze/settings/tree/c;->a:Lcom/waze/settings/tree/c;
    sget-object v5, Lcom/waze/settings/bj;->a:Lcom/waze/settings/bj;
    new-instance v6, Lcom/waze/settings/BeelineDevices;
    invoke-direct {v6}, Lcom/waze/settings/BeelineDevices;-><init>()V
    invoke-static {v6}, Ljava/util/Collections;->singletonList(Ljava/lang/Object;)Ljava/util/List;
    move-result-object v6
    invoke-direct/range {v0 .. v6}, Lcom/waze/settings/tree/d/o;-><init>(Ljava/lang/String;Ljava/lang/String;Lcom/waze/ui/aa/n;Lcom/waze/settings/tree/d;Lcom/waze/settings/bj;Ljava/util/List;)V
    return-object v0
.end method
