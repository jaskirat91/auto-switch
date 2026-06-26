# Auto-Switch — Raspberry Pi 8-Channel Relay Controller

A production-ready, lightweight web application for controlling an 8-channel relay board
on a Raspberry Pi. Built with **FastAPI + HTMX + Tailwind CSS** for a responsive,
real-time dashboard accessible from any browser on the local network (or publicly via Ngrok).

---

## ✨ Features

| Feature | Details |
|---|---|
| **Web Dashboard** | Responsive dark-mode UI with animated relay toggles |
| **REST API** | Full OpenAPI/Swagger docs at `/docs` |
| **JWT Auth** | Secure token-based authentication |
| **First-Run Wizard** | 4-step setup flow with live provisioning progress |
| **Scheduling** | Cron + interval triggers via APScheduler (no crontab needed) |
| **Public Access** | Optional Ngrok HTTPS tunnel |
| **Mock GPIO** | Develop on any machine without a Pi |
| **Auto-start** | systemd service with restart-on-failure |
| **Lightweight** | Single Python process, SQLite DB — runs on Pi Zero W |

---

## 🗂️ Project Structure

```
auto-switch/
├── app/
│   ├── main.py                  # FastAPI entry point + lifecycle
│   ├── config.py                # Settings (pydantic-settings)
│   ├── database.py              # SQLAlchemy + SQLite (WAL mode)
│   ├── models.py                # ORM models
│   ├── schemas.py               # Pydantic schemas
│   ├── hardware/
│   │   ├── gpio_controller.py   # Real RPi.GPIO controller
│   │   └── mock_gpio.py         # Software mock for dev
│   ├── routers/
│   │   ├── auth.py              # /auth/* endpoints
│   │   ├── appliances.py        # /api/appliances/* endpoints
│   │   ├── schedules.py         # /api/schedules/* endpoints
│   │   ├── wizard.py            # /wizard/* setup flow
│   │   └── dashboard.py        # /dashboard/* pages
│   ├── services/
│   │   ├── auth_service.py      # JWT + bcrypt
│   │   ├── scheduler_service.py # APScheduler
│   │   └── ngrok_service.py     # Pyngrok tunnel
│   └── templates/
│       ├── base.html            # Shared layout
│       ├── wizard/              # 4-step wizard templates
│       └── dashboard/           # Dashboard page templates
├── requirements.txt
├── setup.sh                     # Pi bootstrap script
├── auto-switch.service          # systemd unit
└── env.example                  # Configuration template
```

---

## 🚀 Quick Start

### Raspberry Pi (Production)

```bash
# Clone or copy the project to your Pi
cd /home/pi
git clone <repo-url> auto-switch
cd auto-switch

# Run the setup script (installs everything)
chmod +x setup.sh
sudo ./setup.sh
```

The script will:
- Install Python, GPIO libraries, and pip packages
- Generate a `.env` file with a random secret key
- Install and start the `auto-switch` systemd service
- Print the local URL when done

**Default credentials:** `admin` / `123456` — **change immediately!**

---

### macOS / Linux (Development with Mock GPIO)

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp env.example .env
# Edit .env: set MOCK_GPIO=true

# Create data directory
mkdir -p data

# Run development server
uvicorn app.main:app --reload --port 8000
```

Open: [http://localhost:8000](http://localhost:8000)

---

## 🔌 GPIO Pin Mapping

Default BCM pin assignments for the 8 relay channels:

| Channel | BCM Pin | Physical Pin |
|---------|---------|--------------|
| 1 | GPIO 17 | Pin 11 |
| 2 | GPIO 18 | Pin 12 |
| 3 | GPIO 27 | Pin 13 |
| 4 | GPIO 22 | Pin 15 |
| 5 | GPIO 23 | Pin 16 |
| 6 | GPIO 24 | Pin 18 |
| 7 | GPIO 25 | Pin 22 |
| 8 | GPIO 4  | Pin 7  |

> The relay board is assumed to be **active-low** (most common). Set `RELAY_ACTIVE_LOW = False`
> in `gpio_controller.py` if your board uses active-high logic.

---

## 🔐 API Reference

Full interactive docs: `http://<pi-ip>:8000/docs`

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `POST` | `/auth/login` | — | Get JWT token |
| `POST` | `/auth/change-password` | ✓ | Update password |
| `GET` | `/api/appliances` | ✓ | List all appliances |
| `POST` | `/api/appliances/{id}/toggle` | ✓ | Toggle relay |
| `PATCH` | `/api/appliances/{id}` | ✓ | Rename / enable/disable |
| `GET` | `/api/schedules` | ✓ | List schedules |
| `POST` | `/api/schedules` | ✓ | Create schedule |
| `DELETE` | `/api/schedules/{id}` | ✓ | Delete schedule |
| `PATCH` | `/api/schedules/{id}/toggle` | ✓ | Enable/disable schedule |
| `GET` | `/api/system-info` | ✓ | System information |
| `POST` | `/api/ngrok/toggle` | ✓ | Start/stop Ngrok |
| `GET` | `/health` | — | Health check |

---

## 🕐 Schedule Examples

**Cron trigger** (turn ON daily at 8:00 AM):
```json
{
  "appliance_id": 1,
  "label": "Morning ON",
  "action": "ON",
  "trigger_type": "cron",
  "cron_expression": "0 8 * * *"
}
```

**Interval trigger** (toggle every hour):
```json
{
  "appliance_id": 2,
  "label": "Hourly cycle",
  "action": "OFF",
  "trigger_type": "interval",
  "interval_seconds": 3600
}
```

---

## 🌐 Ngrok Public Access

1. Sign up at [ngrok.com](https://ngrok.com) and copy your authtoken
2. Add to `.env`:
   ```
   NGROK_AUTHTOKEN=your_token_here
   NGROK_ENABLED=true
   ```
3. Restart the service: `systemctl restart auto-switch`
4. The public URL appears in Settings → Public Access

---

## 🛠️ Service Management

```bash
# View real-time logs
journalctl -u auto-switch -f

# Stop / start / restart
systemctl stop auto-switch
systemctl start auto-switch
systemctl restart auto-switch

# Check status
systemctl status auto-switch

# Disable auto-start
systemctl disable auto-switch
```

---

## ⚙️ Configuration Reference

| Variable | Default | Description |
|----------|---------|-------------|
| `HOST` | `0.0.0.0` | Bind address |
| `PORT` | `8000` | HTTP port |
| `DEBUG` | `false` | Enable debug logging |
| `SECRET_KEY` | *(random)* | JWT signing key |
| `MOCK_GPIO` | `false` | Use software GPIO mock |
| `NGROK_AUTHTOKEN` | *(empty)* | Ngrok auth token |
| `NGROK_ENABLED` | `false` | Auto-start tunnel |

---

## 📝 License

MIT — Use freely, modify freely.
