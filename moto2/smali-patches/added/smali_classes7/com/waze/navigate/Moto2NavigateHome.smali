.class public final Lcom/waze/navigate/Moto2NavigateHome;
.super Ljava/lang/Object;
.implements Lg/h/a/l;

.field private final onMissingHome:Ljava/lang/Runnable;

.method private constructor <init>(Ljava/lang/Runnable;)V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, Lcom/waze/navigate/Moto2NavigateHome;->onMissingHome:Ljava/lang/Runnable;
    return-void
.end method

.method public static request(Ljava/lang/Runnable;)V
    .locals 2
    const-class v0, Lcom/waze/favorites/j;
    invoke-static {v0}, Lkotlinx/coroutines/db;->u(Ljava/lang/Class;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Lcom/waze/favorites/j;
    new-instance v1, Lcom/waze/navigate/Moto2NavigateHome;
    invoke-direct {v1, p0}, Lcom/waze/navigate/Moto2NavigateHome;-><init>(Ljava/lang/Runnable;)V
    # Same asynchronous Home lookup used by the Waze shortcut.
    invoke-virtual {v0, v1}, Lcom/waze/favorites/j;->b(Lg/h/a/l;)V
    return-void
.end method

.method public invoke(Ljava/lang/Object;)Ljava/lang/Object;
    .locals 12
    check-cast p1, Lcom/waze/place/data/AddressItem;
    if-nez p1, :navigate
    iget-object v0, p0, Lcom/waze/navigate/Moto2NavigateHome;->onMissingHome:Ljava/lang/Runnable;
    invoke-interface {v0}, Ljava/lang/Runnable;->run()V
    goto :done

    :navigate
    const-class v0, Lcom/waze/modules/navigation/bn;
    invoke-static {v0}, Lkotlinx/coroutines/db;->u(Ljava/lang/Class;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Lcom/waze/modules/navigation/bn;

    # Use the Home shortcut destination with route selection set to NEVER_SHOW.
    new-instance v1, Lcom/waze/modules/navigation/ak;
    sget-object v2, Lcom/waze/modules/navigation/ad;->z:Lcom/waze/modules/navigation/ad;
    new-instance v3, Lcom/waze/modules/navigation/ae;
    invoke-direct {v3, p1}, Lcom/waze/modules/navigation/ae;-><init>(Lcom/waze/place/data/AddressItem;)V
    const/4 v4, 0x0
    const/4 v5, 0x0
    const/4 v6, 0x0
    sget-object v7, Lcom/waze/modules/navigation/ao;->b:Lcom/waze/modules/navigation/ao;
    const/4 v8, 0x0
    const/4 v9, 0x0
    const/4 v10, 0x0
    # Clear the 0x20 default bit so the constructor keeps NEVER_SHOW.
    const/16 v11, 0x3dc
    invoke-direct/range {v1 .. v11}, Lcom/waze/modules/navigation/ak;-><init>(Lcom/waze/modules/navigation/ad;Lcom/waze/modules/navigation/ag;Lcom/waze/az/d/s;ZLcom/waze/modules/navigation/ap;Lcom/waze/modules/navigation/ao;ZLcom/waze/modules/navigation/an;Ljava/util/UUID;I)V
    invoke-interface {v0, v1}, Lcom/waze/modules/navigation/bn;->e(Lcom/waze/modules/navigation/ak;)Lcom/waze/shared_infra/coordinators/c;
    move-result-object v0
    invoke-virtual {v0}, Lcom/waze/shared_infra/coordinators/c;->d()Lkotlinx/coroutines/am;

    :done
    sget-object v0, Lg/ab;->a:Lg/ab;
    return-object v0
.end method
