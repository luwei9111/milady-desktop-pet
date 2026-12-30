# Milady Desktop Pet

A little Milady who lives on your Windows desktop.

![Milady](sprites/open.png)

## Download

1. Download [MiladyPet.exe](https://github.com/luwei9111/milady-desktop-pet/raw/main/MiladyPet.exe).
2. Double-click it. There is nothing to install.

The app isn't code-signed, so Windows may show a SmartScreen warning the first time you open it. If you'd rather not run a downloaded exe, you can build it yourself (see below).

## What she does

- Breathes, blinks, wanders around and says hi
- **Click** her for hearts
- **Drag** her to pick her up, and let go to throw her
- Falls asleep when you've been away for 3 minutes
- **Right-click** for size, wandering, naps, always-on-top and quit

She makes no network connections and saves nothing to your PC.

## Build it yourself

Uses the C# compiler that comes with 64-bit Windows. From this folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

What she says is in the lists near the top of `MiladyPet.cs`, and her faces are in `sprites/`.
