#!/usr/bin/env bash
# MONSTRONION HOST uninstaller - by Monsif Hmouri
#   bash uninstall.sh            remove the program, keep your sites and onion keys
#   bash uninstall.sh --purge    also delete ALL sites and onion keys (cannot be undone)
#   -y, --yes                    do not ask for confirmation
set -u

main() {
    local PURGE=0 YES=0 arg
    for arg in "$@"; do
        case "$arg" in
            --purge) PURGE=1 ;;
            -y|--yes) YES=1 ;;
            -h|--help) sed -n '2,6p' "${BASH_SOURCE[0]}"; return 0 ;;
            *) echo "[x] Unknown option: $arg"; return 1 ;;
        esac
    done

    local APP BIN DATA UNITS CTL
    if [[ "${PREFIX:-}" == *com.termux* ]]; then
        APP="$PREFIX/share/monstronion-host"; BIN="$PREFIX/bin"
    elif [[ $EUID -eq 0 ]]; then
        APP="/opt/monstronion-host"; BIN="/usr/local/bin"
    else
        APP="$HOME/.local/share/monstronion-host"; BIN="$HOME/.local/bin"
    fi
    DATA="${MONSTRONION_HOME:-$HOME/.monstronion}"

    if [[ $PURGE -eq 1 && $YES -eq 0 ]]; then
        echo "[!] This permanently deletes ALL your sites and onion keys in: $DATA"
        echo "[!] Your website folders are NOT touched. Make a backup first if you need the addresses."
        read -r -p "Type DELETE to confirm: " answer
        [[ "$answer" == "DELETE" ]] || { echo "[*] Cancelled."; return 1; }
    fi

    if command -v systemctl >/dev/null 2>&1; then
        if [[ $EUID -eq 0 ]]; then UNITS=/etc/systemd/system; CTL=(systemctl)
        else UNITS="$HOME/.config/systemd/user"; CTL=(systemctl --user); fi
        local unit
        for unit in "$UNITS"/monstronion-*.service; do
            [[ -e "$unit" ]] || continue
            "${CTL[@]}" disable --now "$(basename "$unit")" >/dev/null 2>&1
            rm -f "$unit"
            echo "[+] Service removed: $(basename "$unit")"
        done
        "${CTL[@]}" daemon-reload >/dev/null 2>&1
    fi

    if [[ -x "$APP/bin/monstronion" && -d "$DATA/services" ]]; then
        local dir
        for dir in "$DATA"/services/*/; do
            [[ -d "$dir" ]] || continue
            MONSTRONION_HOME="$DATA" "$APP/bin/monstronion" stop "$(basename "$dir")" >/dev/null 2>&1
        done
    fi

    rm -f "$BIN/monstronion"
    rm -rf "$APP"
    echo "[+] Program removed."

    if [[ $PURGE -eq 1 ]]; then
        rm -rf "$DATA"
        echo "[+] All data deleted: $DATA"
    else
        echo "[*] Your sites and keys are kept in $DATA"
        echo "[*] Delete them too with: bash uninstall.sh --purge"
    fi
    echo "[*] Tor itself was not removed. To remove it: sudo apt remove tor"
    return 0
}

main "$@"
exit $?
