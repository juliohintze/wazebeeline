.class public final LMoto2MapControl;
.super Ljava/lang/Object;
.implements Lg/h/a/l;

.field private static final FACTORY:LMoto2MapControl;

.method static constructor <clinit>()V
    .locals 1
    new-instance v0, LMoto2MapControl;
    invoke-direct {v0}, LMoto2MapControl;-><init>()V
    sput-object v0, LMoto2MapControl;->FACTORY:LMoto2MapControl;
    return-void
.end method

.method private constructor <init>()V
    .locals 0
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method public invoke(Ljava/lang/Object;)Ljava/lang/Object;
    .locals 0
    check-cast p1, Landroid/content/Context;
    invoke-static {p1}, LMoto2Waze;->createMapButton(Landroid/content/Context;)Landroid/view/View;
    move-result-object p1
    return-object p1
.end method

.method public static compose(Landroidx/compose/ui/Modifier;Landroidx/compose/runtime/Composer;)V
    .locals 6
    sget v0, Landroid/os/Build$VERSION;->SDK_INT:I
    const/16 v1, 0x21
    if-lt v0, v1, :done

    sget-object v0, LMoto2MapControl;->FACTORY:LMoto2MapControl;
    const/high16 v1, 0x42600000    # 56 dp
    invoke-static {p0, v1}, Landroidx/compose/foundation/layout/SizeKt;->size-3ABfNKs(Landroidx/compose/ui/Modifier;F)Landroidx/compose/ui/Modifier;
    move-result-object v1
    # Use the Waze theme supplied to the surrounding map controls.
    invoke-static {p1}, Lcom/waze/uid/s;->i(Landroidx/compose/runtime/Composer;)Z
    move-result v3
    new-instance v2, LMoto2MapThemeUpdate;
    invoke-direct {v2, v3}, LMoto2MapThemeUpdate;-><init>(Z)V
    move-object v3, p1
    const/4 v4, 0x6
    const/4 v5, 0x0
    invoke-static/range {v0 .. v5}, Landroidx/compose/ui/viewinterop/AndroidView_androidKt;->AndroidView(Lg/h/a/l;Landroidx/compose/ui/Modifier;Lg/h/a/l;Landroidx/compose/runtime/Composer;II)V

    :done
    return-void
.end method
