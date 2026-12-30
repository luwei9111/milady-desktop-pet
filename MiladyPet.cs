using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;

[assembly: AssemblyTitle("Milady Desktop Pet")]

class Pet : Window
{
    [StructLayout(LayoutKind.Sequential)] struct LII { public uint cb; public uint t; }
    [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LII i);
    [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int i);
    [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr h, int i, int v);

    const double Aspect = 700.0 / 875.0, Side = 50, Top_ = 74;
    readonly Dictionary<string, BitmapSource> img = new Dictionary<string, BitmapSource>();
    readonly Random rnd = new Random();
    readonly Canvas root = new Canvas();
    readonly Image pic = new Image();
    readonly ScaleTransform squash = new ScaleTransform(1, 1), flip = new ScaleTransform(1, 1);
    readonly RotateTransform lean = new RotateTransform();
    readonly Border bubble = new Border();
    readonly TextBlock text = new TextBlock();
    class Bit { public TextBlock el; public double x, y, vx, vy, life; }
    readonly List<Bit> bits = new List<Bit>();

    double petH, x, y, vx, vy, t, last = -1;
    double blinkAt = 2, blinkT = -1, happyUntil, bubbleUntil, thinkAt = 5, land = 9, zAt, targetX, hopT;
    bool walking, dragging, moved, wander = true, asleep, manualSleep;
    Point grab; double lastDx, lastDy, faceTo = 1;
    string shown = "";
    static readonly string[] Pokes = { "hehe", "hi hi", "oh! hello", "that tickles", "*happy noises*", "you're doing great", "boop", "again!" };
    static readonly string[] Idle = { "gm", "drink some water?", "nice weather in here", "what are we working on?", "sit up straight ok", "i like it here", "*adjusts fez*" };
    static readonly string[] Drops = { "wheee", "oof", "do that again", "i'm ok!" };

    Pet(double h)
    {
        petH = h;
        foreach (var n in new[] { "open", "half", "closed", "happy" })
            using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(n + ".png"))
            { var f = BitmapFrame.Create(s, BitmapCreateOptions.None, BitmapCacheOption.OnLoad); f.Freeze(); img[n] = f; }
        Title = "Milady"; WindowStyle = WindowStyle.None; AllowsTransparency = true; Background = Brushes.Transparent;
        Topmost = true; ShowInTaskbar = false; ShowActivated = false; ResizeMode = ResizeMode.NoResize;
        RenderOptions.SetBitmapScalingMode(pic, BitmapScalingMode.HighQuality);
        var g = new TransformGroup(); g.Children.Add(flip); g.Children.Add(squash); g.Children.Add(lean);
        pic.RenderTransform = g; pic.RenderTransformOrigin = new Point(.56, 1); pic.Stretch = Stretch.Fill;
        text.FontFamily = new FontFamily("Segoe UI"); text.FontSize = 14; text.Foreground = new SolidColorBrush(Color.FromRgb(35, 38, 42));
        bubble.Child = text; bubble.Background = Brushes.White; bubble.BorderBrush = text.Foreground; bubble.BorderThickness = new Thickness(1.5);
        bubble.CornerRadius = new CornerRadius(12); bubble.Padding = new Thickness(11, 5, 11, 6); bubble.Visibility = Visibility.Hidden; bubble.IsHitTestVisible = false;
        root.Children.Add(pic); root.Children.Add(bubble); Content = root;
        Face("open"); Resize(h);
        pic.Cursor = Cursors.Hand;
        pic.MouseLeftButtonDown += Down; pic.MouseMove += Drag; pic.MouseLeftButtonUp += Up;
        pic.LostMouseCapture += delegate { dragging = false; };
        pic.ContextMenu = Menu();
        SourceInitialized += delegate   // keep her out of alt-tab
        { var hw = new WindowInteropHelper(this).Handle; SetWindowLong(hw, -20, GetWindowLong(hw, -20) | 0x80); };
    }

    Rect Area { get { return SystemParameters.WorkArea; } }
    double PetW { get { return petH * Aspect; } }
    double Floor { get { return Area.Bottom - Height; } }
    double MinX { get { return Area.Left - Side; } }
    double MaxX { get { return Area.Right - Width + Side; } }

    void Resize(double h)
    {
        double mid = x + Width / 2; petH = h; bool first = double.IsNaN(Width);
        Width = PetW + Side * 2; Height = petH + Top_; pic.Width = PetW; pic.Height = petH;
        Canvas.SetLeft(pic, Side); Canvas.SetTop(pic, Top_);
        x = first ? Area.Right - Width - 60 : mid - Width / 2; y = Floor; vx = vy = 0; walking = false; Place();
    }
    void Place() { x = Math.Max(MinX, Math.Min(MaxX, x)); Left = x; Top = y; }
    void Face(string n) { if (shown != n) { shown = n; pic.Source = img[n]; } }
    string Pick(string[] a) { return a[rnd.Next(a.Length)]; }

    void Say(string s, double secs)
    {
        text.Text = s; bubble.Measure(new Size(400, 100)); bubble.Visibility = Visibility.Visible; bubbleUntil = t + secs;
        Canvas.SetLeft(bubble, Math.Max(0, (Width - bubble.DesiredSize.Width) / 2)); Canvas.SetTop(bubble, Top_ - bubble.DesiredSize.Height - 22);
    }
    void Emit(string s, Color c, double size, double px, double py, double dx, double dy)
    {
        var b = new Bit { x = px, y = py, vx = dx, vy = dy, life = 1.5 };
        b.el = new TextBlock { Text = s, FontSize = size, FontWeight = FontWeights.Bold, Foreground = new SolidColorBrush(c), IsHitTestVisible = false, FontFamily = new FontFamily("Segoe UI Symbol") };
        root.Children.Add(b.el); bits.Add(b); Canvas.SetLeft(b.el, px); Canvas.SetTop(b.el, py);
    }
    void Poke()
    {
        manualSleep = false; asleep = false; happyUntil = t + 1.8; hopT = .001; Say(Pick(Pokes), 2.2);
        for (int i = 0; i < 6; i++) Emit("\u2665", Color.FromRgb(214, 30, 62), 13 + rnd.Next(10), Side + PetW * rnd.NextDouble(), Top_ + petH * .3 * rnd.NextDouble(), rnd.Next(-25, 26), -35 - rnd.Next(30));
    }

    void Down(object s, MouseButtonEventArgs e) { grab = e.GetPosition(this); dragging = true; moved = false; walking = false; lastDx = lastDy = 0; pic.CaptureMouse(); }
    void Drag(object s, MouseEventArgs e)
    {
        if (!dragging) return;
        var p = e.GetPosition(this); double dx = p.X - grab.X, dy = p.Y - grab.Y;
        if (!moved && Math.Abs(dx) + Math.Abs(dy) < 5) return;
        moved = true; asleep = manualSleep = false; x += dx; y += dy; lastDx = lastDx * .6 + dx * .4; lastDy = lastDy * .6 + dy * .4; Place();
    }
    void Up(object s, MouseButtonEventArgs e)
    {
        if (!dragging) return;
        dragging = false; pic.ReleaseMouseCapture();
        if (!moved) Poke(); else { vx = Math.Max(-1400, Math.Min(1400, lastDx * 45)); vy = Math.Max(-1400, Math.Min(900, lastDy * 45)); }
    }

    ContextMenu Menu()
    {
        var m = new ContextMenu();
        var w = new MenuItem { Header = "Wander around", IsCheckable = true, IsChecked = true }; w.Click += delegate { wander = w.IsChecked; walking = false; };
        var z = new MenuItem { Header = "Take a nap" }; z.Click += delegate { manualSleep = !manualSleep; asleep = manualSleep; walking = false; };
        var top = new MenuItem { Header = "Always on top", IsCheckable = true, IsChecked = true }; top.Click += delegate { Topmost = top.IsChecked; };
        var size = new MenuItem { Header = "Size" };
        foreach (var kv in new[] { new KeyValuePair<string, double>("Small", 150), new KeyValuePair<string, double>("Medium", 230), new KeyValuePair<string, double>("Large", 340) })
        { double h = kv.Value; var i = new MenuItem { Header = kv.Key }; i.Click += delegate { Resize(h); }; size.Items.Add(i); }
        var q = new MenuItem { Header = "Bye (quit)" }; q.Click += delegate { Application.Current.Shutdown(); };
        m.Opened += delegate { z.Header = asleep ? "Wake up" : "Take a nap"; };
        m.Items.Add(size); m.Items.Add(w); m.Items.Add(z); m.Items.Add(top); m.Items.Add(new Separator()); m.Items.Add(q);
        return m;
    }

    void Step(double dt)
    {
        t += dt;
        bool air = !dragging && y < Floor - .5;
        if (air || (!dragging && vy < 0))
        {
            vy += 2600 * dt; x += vx * dt; y += vy * dt;
            if (x < MinX || x > MaxX) vx = -vx * .5;
            if (y >= Floor) { y = Floor; if (vy > 350) { land = 0; if (vy > 1000) Say(Pick(Drops), 1.8); } vy = vy > 700 ? -vy * .28 : 0; vx *= .5; if (vy == 0) vx = 0; }
            Place();
        }
        else if (!dragging && y > Floor) { y = Floor; Place(); }

        if (!asleep && !dragging && !air && t > thinkAt)
        {
            thinkAt = t + 5 + rnd.NextDouble() * 9; double r = rnd.NextDouble();
            if (wander && r < .55) { targetX = Math.Max(MinX + Side, Math.Min(MaxX - Side, x + (rnd.NextDouble() - .5) * 900)); walking = Math.Abs(targetX - x) > 40; }
            else if (r < .72) Say(Pick(Idle), 3);
        }
        double hop = 0, tilt = Math.Sin(t * 1.1) * 1.3, sq = Math.Sin(t * 2.4) * .009;
        if (walking && !air && !dragging)
        {
            double d = targetX - x; faceTo = d > 0 ? 1 : -1; x += Math.Sign(d) * Math.Min(Math.Abs(d), 75 * dt); Place();
            hop = Math.Abs(Math.Sin(t * 7)) * petH * .035; tilt = Math.Sin(t * 7) * 4; if (Math.Abs(d) < 1) { walking = false; thinkAt = t + 3 + rnd.NextDouble() * 5; }
        }
        if (hopT > 0) { hopT += dt; double u = hopT / .7; if (u >= 1) hopT = 0; else hop = Math.Abs(Math.Sin(u * Math.PI * 2)) * petH * .07 * (1 - u * .4); }
        if (dragging && moved) { tilt = Math.Max(-16, Math.Min(16, lastDx * 1.6)) + Math.Sin(t * 9) * 2; sq = .03; lastDx *= .93; lastDy *= .93; }
        if (land < .6) { land += dt; sq -= .16 * Math.Exp(-land * 7) * Math.Cos(land * 22); }
        if (asleep) { tilt = 5 + Math.Sin(t * .9); sq = Math.Sin(t * 1.4) * .016; }
        squash.ScaleY = 1 + sq; squash.ScaleX = 1 - sq * .7;
        flip.ScaleX += (faceTo - flip.ScaleX) * Math.Min(1, dt * 12);
        lean.Angle += (tilt - lean.Angle) * Math.Min(1, dt * 14);
        Canvas.SetTop(pic, Top_ - hop + (dragging || air ? 0 : Math.Sin(Math.Abs(lean.Angle) * Math.PI / 180) * PetW * .4)); // sink a little so a lean never lifts a corner

        if (blinkT < 0 && t > blinkAt) blinkT = 0;
        string f = "open";
        if (blinkT >= 0) { blinkT += dt; f = blinkT < .05 ? "half" : blinkT < .13 ? "closed" : "half"; if (blinkT > .19) { blinkT = -1; blinkAt = t + (rnd.NextDouble() < .2 ? .15 : 2 + rnd.NextDouble() * 4); f = "open"; } }
        if (dragging && moved) f = "open";
        if (t < happyUntil) f = "happy";
        if (asleep) { f = "closed"; if (t > zAt) { zAt = t + 1.3; Emit("z", Color.FromRgb(120, 150, 215), 15 + rnd.Next(9), Side + PetW * .72, Top_ + petH * .05, 12, -30); } }
        Face(f);
        if (bubble.Visibility == Visibility.Visible && t > bubbleUntil) bubble.Visibility = Visibility.Hidden;
        for (int i = bits.Count - 1; i >= 0; i--)
        {
            var b = bits[i]; b.life -= dt; b.x += b.vx * dt; b.y += b.vy * dt; Canvas.SetLeft(b.el, b.x); Canvas.SetTop(b.el, b.y); b.el.Opacity = Math.Max(0, Math.Min(1, b.life));
            if (b.life <= 0) { root.Children.Remove(b.el); bits.RemoveAt(i); }
        }
    }
    void Tick(object s, EventArgs e)
    {
        double now = ((RenderingEventArgs)e).RenderingTime.TotalSeconds; if (last < 0) last = now;
        double dt = now - last; if (dt < .015) return; last = now;
        if (!manualSleep)
        {
            var l = new LII { cb = 8 }; GetLastInputInfo(ref l); bool idle = unchecked((uint)Environment.TickCount - l.t) > 180000;
            if (idle && !asleep) { asleep = true; walking = false; } else if (!idle && asleep) { asleep = false; Say("oh, you're back!", 2.5); }
        }
        Step(Math.Min(dt, .05));
    }

    // --shots <dir>: render key poses to PNG for checking, then exit
    void Shot(string file)
    {
        root.Measure(new Size(Width, Height)); root.Arrange(new Rect(0, 0, Width, Height)); root.UpdateLayout();
        var r = new RenderTargetBitmap((int)Width, (int)Height, 96, 96, PixelFormats.Pbgra32); r.Render(root);
        var p = new PngBitmapEncoder(); p.Frames.Add(BitmapFrame.Create(r)); using (var o = File.Create(file)) p.Save(o);
    }
    void Run(double secs) { for (double k = 0; k < secs; k += 1 / 60.0) Step(1 / 60.0); }
    void Shots(string d)
    {
        var log = new List<string>(); thinkAt = 1e9; wander = false;
        Run(1); Shot(d + "\\1_idle.png");
        Poke(); Run(.35); Shot(d + "\\2_poke.png"); Run(3);
        log.Add("bubble hidden after poke: " + (bubble.Visibility == Visibility.Hidden) + ", hearts left: " + bits.Count);
        targetX = x - 200; walking = true; double x0 = x; Run(1.2); Shot(d + "\\3_walk_left.png"); Run(4);
        log.Add("walked: " + Math.Round(x - x0) + " (want -200), stopped: " + !walking);
        y = Floor - 500; vx = -300; Run(3); log.Add("after drop, off floor by: " + Math.Round(y - Floor, 2) + ", vy=" + vy);
        y = Floor - 300; vx = -9000; Run(4); log.Add("hard throw stays on screen: " + (x >= MinX && x <= MaxX));
        asleep = manualSleep = true; Run(3); Shot(d + "\\4_sleep.png"); asleep = manualSleep = false;
        foreach (double h in new double[] { 150, 340 }) { Resize(h); Run(.5); log.Add("size " + h + " on floor: " + (Math.Abs(Top + Height - Area.Bottom) < 1)); }
        File.WriteAllLines(d + "\\log.txt", log.ToArray());
    }

    [STAThread]
    static void Main(string[] a)
    {
        if (a.Length == 2 && a[0] == "--shots") { new Application(); new Pet(230).Shots(a[1]); return; }
        bool mine; using (var one = new Mutex(true, "MiladyDesktopPet", out mine))
        {
            if (!mine) return;
            var app = new Application(); var p = new Pet(230);
            CompositionTarget.Rendering += p.Tick; p.Loaded += delegate { p.Say("hi!", 3); };
            app.Run(p);
        }
    }
}
