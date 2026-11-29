# Deploying StoryBox on Raspberry Pi 3B+

Hardware target:
- **Board**: Raspberry Pi 3B+
- **Display**: Raspberry Pi Touch Display 2 (5-inch, 720 x 1280 native portrait)
- **Audio**: Waveshare WM8960 Audio HAT

## 1. Install the WM8960 Audio HAT Driver
```bash
git clone https://github.com/waveshareteam/WM8960-Audio-HAT
cd WM8960-Audio-HAT
sudo ./install.sh
sudo reboot
```

After rebooting, verify the sound card index (`wm8960soundcard`):
```bash
aplay -l
```

Set initial ALSA mixer routes and save state:
```bash
alsamixer -c 1
sudo alsactl --file=/etc/wm8960-soundcard/wm8960_asound.state store
```
StoryBox automatically detects the `wm8960` ALSA card on Linux and enforces the parent **Max Volume Limit** directly via `amixer`.

## 2. Screen Orientation (5" Touch Display 2)
The 5-inch Touch Display 2 defaults to `720 x 1280` portrait.
- **If your 3D-printed case holds it upright (portrait)**: no rotation needed—StoryBox adapts natively to 2-column cover tiles.
- **If your 3D-printed case holds it sideways (landscape)**: rotate `DSI-1` by `90` or `270` degrees in Raspberry Pi OS **Screen Configuration** (or `/boot/firmware/cmdline.txt` / `wayfire.ini`), and StoryBox switches to 3-column shelf + side-by-side Now Playing layout automatically.

## 3. Install & Autostart StoryBox Kiosk
```bash
chmod +x raspberry-pi/install-kiosk.sh
./raspberry-pi/install-kiosk.sh
```

## 4. Access the Parent Web Portal over Wi-Fi
Open a browser on your phone or computer connected to the same Wi-Fi network and visit:
`http://<pi-ip>:3000/parent` (or `http://<pi-hostname>.local:3000/parent`)
From there you can upload MP3s/audiobooks, rescan the `media/` folder, set the headphone volume limit, and switch WM8960 output between headphones and speaker.
