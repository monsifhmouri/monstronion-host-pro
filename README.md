<div align="center">

<img src="assets/logo.png" width="300" alt="MONSTRONION HOST PRO">

# 🧅 MONSTRONION HOST

**Your website on the Tor network, one command from your terminal.**

![Python](https://img.shields.io/badge/Python-3.8%2B-blue?style=flat-square&logo=python)
![Platform](https://img.shields.io/badge/Platform-Linux-black?style=flat-square&logo=linux)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

[![Telegram](https://img.shields.io/badge/Telegram-Contact-blue?style=flat-square&logo=telegram)](http://t.me/monstr_m1nd)
[![Instagram](https://img.shields.io/badge/Instagram-Follow-purple?style=flat-square&logo=instagram)](https://www.instagram.com/httpx.mrmonsif/)
[![LinkedIn](https://img.shields.io/badge/LinkedIn-Connect-0A66C2?style=flat-square&logo=linkedin)](https://www.linkedin.com/in/monsifhmouri/)

[English](#english) · [العربية](#arabic)

</div>

<a id="english"></a>

## English

MONSTRONION HOST publishes a website folder, or an app running on a local port, as a Tor v3 onion service. No domain, public IP or open ports needed. Pure Python, no pip packages.

### Features

- Interactive terminal menu and full command line
- Automatic installation of missing requirements
- Local web control panel protected by a random token
- 24/7 mode (systemd) or timed hosting (`--for 2h`)
- Hardened static server: localhost only, no hidden files, no directory listing, no visitor logs
- Privacy scan for sensitive files, external resources and image metadata
- Private sites with Tor client authorization
- Backup and restore of your onion address
- Custom address prefix (for example `monsif...onion`)
- Tor bridges, diagnostics and a bilingual help page

### Install

```bash
git clone https://github.com/monsifhmouri/monstronion-host.git
cd monstronion-host
bash install.sh
monstronion install
```

### Quick start

```bash
monstronion add mysite --template landing   # or: --dir ~/my-website  /  --port 3000
monstronion start mysite                    # prints your .onion address
monstronion list
monstronion stop mysite
```

Run `monstronion` alone to open the menu.

### Commands

| Command | Description |
|---|---|
| `install [-y]` | Install missing requirements |
| `add NAME --dir PATH \| --port N \| --template T` | Register a site |
| `add NAME --dir PATH --prefix XXX` | Onion address starting with your letters (1-7, needs `mkp224o`) |
| `start NAME [--for 30m\|2h\|7d] [--foreground]` | Publish |
| `stop NAME` / `list` / `logs NAME` | Manage |
| `service enable\|disable NAME` | 24/7 mode |
| `panel [--port 8800]` | Web control panel |
| `scan NAME` | Privacy scan |
| `client add\|remove\|list NAME [CLIENT]` | Private access |
| `backup NAME [--output FILE]` / `restore NAME FILE` | Onion keys |
| `bridge add\|list\|clear` | Tor bridges |
| `doctor [NAME]` | Diagnose problems |
| `docs [--port 8000] [--onion]` | Help page |
| `remove NAME` | Delete a site and its keys |
| `uninstall [--purge] [-y]` | Remove the program (`--purge` also deletes all sites and keys) |

On a VPS, reach the panel through SSH: `ssh -L 8800:127.0.0.1:8800 user@server`

### Help and troubleshooting

```bash
monstronion docs            # local help page (Arabic / English)
monstronion docs --onion    # publish it as an onion site
```

The page is also in [`docs/index.html`](docs/index.html) and covers installation, usage and error solutions.

### Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

The tests use a stand-in for Tor, so they run offline.

---

<a id="arabic"></a>

<div dir="rtl">

## العربية

**MONSTRONION HOST** أداة تنشر مجلد موقعك، أو تطبيقاً يعمل على منفذ محلي، كخدمة أونيون على شبكة تور. لا تحتاج إلى دومين ولا IP عام. مكتوبة بلغة Python دون أي مكتبات إضافية.

### المزايا

- قائمة تفاعلية في الترمنال وأوامر كاملة
- تثبيت المتطلبات الناقصة تلقائياً
- لوحة تحكم محلية محمية برمز سري
- تشغيل دائم 24/7 أو لمدة محددة
- خادم محمي لا يسجل الزوار
- فحص الخصوصية قبل النشر
- مواقع خاصة بمفاتيح دخول
- نسخ احتياطي لعنوان الأونيون
- عنوان أونيون يبدأ بحروف تختارها (حتى 7 حروف)
- دعم جسور تور وتشخيص الأعطال وصفحة شرح بالعربية والإنجليزية

### التثبيت

</div>

```bash
git clone https://github.com/monsifhmouri/monstronion-host.git
cd monstronion-host
bash install.sh
monstronion install
```

<div dir="rtl">

### البداية السريعة

</div>

```bash
monstronion add mysite --template arabic
monstronion start mysite
monstronion stop mysite
```

<div dir="rtl">

للشرح الكامل وحلول الأخطاء شغّل `monstronion docs`.

</div>

---

## Disclaimer / تنبيه

Use this tool lawfully. No tool can guarantee anonymity: review your content before publishing.

<div dir="rtl">

استعمل الأداة فيما يسمح به القانون. لا توجد أداة تضمن المجهولية، فراجع محتواك قبل النشر.

</div>

## Author

**Monsif Hmouri** · MIT License
