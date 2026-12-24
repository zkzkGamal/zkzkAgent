"""v2's read-only rules: network programs, and small network tests only (Phase 3 design §8.4)."""

import shlex

import pytest

from fake_paths import NO_LINKS
from linux_ai.domain.read_only import classify
from zkzk_shared.domain.command_policy import Tier

PASS = [
    "ip a", "ip -br a", "ip -brief address", "ip -4 addr show dev eth0", "ip link", "ip -s link show eth0", "ip route",
    "ip route show default", "ip route get 1.1.1.1", "ip neigh", "ip rule list", "ip -j -d link",
    "ss -tulnp", "ss -s", "ss -tn state established", "ss -tlnp 'sport = :80'",
    "ping -c 3 192.168.1.1", "ping -c1 -W 2 example.org", "ping -4 -n -c 5 -I wlan0 example.org",
    "getent hosts example.org", "getent ahosts example.org",
    "networkctl", "networkctl list --no-pager", "networkctl status eth0", "networkctl status -n 20",
    "nmcli", "nmcli general status", "nmcli device status", "nmcli dev show wlan0",
    "nmcli -f SSID,SIGNAL device wifi list",
    "nmcli connection show", "nmcli con show --active", "nmcli connection show 'Home Wi-Fi'", "nmcli radio",
    "nmcli radio wifi",
    "nft list ruleset", "iptables -L -n -v", "iptables -S", "iptables -t nat -nvL PREROUTING", "ip6tables -S INPUT",
    "ufw status", "ufw status verbose", "iw dev", "iw dev wlan0 link", "iw reg get",
    "curl -sI http://127.0.0.1:8080/app/health", "curl -s 'http://localhost/search?q=x'",
    "curl 'http://[::1]:3000/a/b'",
    "curl -s -o /dev/null --max-time 10 https://example.org/", "curl -sSf https://example.org",
    "curl -vk https://example.org:8443/",
]

REFUSED = [
    # ip: anything but show, also in short forms
    "ip link set eth0 down", "ip link s eth0 down", "ip addr add 10.0.0.2/24 dev eth0", "ip a a 10.0.0.2/24 dev eth0",
    "ip route del default", "ip route flush cache", "ip route save", "ip netns exec x ls", "ip -batch cmds",
    "ip -b cmds",
    "ip -n x link", "ip -force link", "ip monitor", "ip a -batch cmds", "ip rule add from 10.0.0.1 table 5",
    "ip neigh flush all", "ip",
    "ss -K dst 1.2.3.4", "ss -tK", "ss --kill", "ss -D out", "ss -F file", "ss -N name", "ss -E",
    # ping: few packets, to one host, with nothing of our own in them
    "ping 192.168.1.1", "ping -c 100 x", "ping -c 1 -c 100 x", "ping -c 0 x", "ping -f -c 3 x",
    "ping -c 3 -p 70617373 x",
    "ping -c 3 -i 0 x", "ping -c 3 -b 192.168.1.255", "ping -c 3 a b",
    "getent hosts a.org b.org",
    "resolvectl status", "resolvectl dns eth0 1.1.1.1",  # even a look starts a stopped systemd-resolved
    "networkctl down eth0", "networkctl reload", "networkctl edit eth0", "networkctl cat eth0", "networkctl list --runtime",
    "nmcli -s connection show home", "nmcli --show-secrets connection show home", "nmcli -show-secrets con show home",
    "nmcli radio wifi off", "nmcli r wifi off", "nmcli connection up home", "nmcli c u home", "nmcli con delete home",
    "nmcli device disconnect wlan0", "nmcli device wifi show-password", "nmcli device wifi connect home password x",
    "nmcli general hostname evil", "nmcli networking off", "nmcli connection show home --ask",
    "nft flush ruleset", "nft -f /tmp/rules", "nft list ruleset -f /tmp/rules", "nft add table x",
    "iptables -F", "iptables -Z", "iptables -L -Z", "iptables -S --modprobe=/tmp/x", "iptables",
    "iptables -A INPUT -j DROP",
    "ufw disable", "ufw", "ufw status off", "iw dev wlan0 disconnect", "iw dev wlan0 set power_save off",
    "iw reg set US",
    # curl: another site only at its front page; no sending, no saving, no redirects, no other kinds of address
    "curl https://example.org/page", "curl https://example.org/?q=x", "curl 'https://example.org?q=x'",
    "curl https://user@example.org/", "curl https://user:pw@example.org/", "curl 'https://example.org/#x'",
    "curl http://localhost@example.org/x", "curl 'http://localhost?@example.org/'",
    "curl http://localhost:80@example.org/x",
    "curl http://127.0.0.1.example.org/x",
    "curl 'http://localhost\\@example.org/x'", "curl http://localhost.example.org/x", "curl https://example.org//x",
    "curl -L https://example.org/", "curl -d x https://example.org/", "curl -X POST http://127.0.0.1/",
    "curl -H X:y https://example.org/", "curl -o /tmp/x http://127.0.0.1/", "curl -O http://127.0.0.1/x",
    "curl --outpu /dev/null http://127.0.0.1/", "curl -K cfg http://127.0.0.1/",
    "curl -T /etc/passwd http://127.0.0.1/",
    "curl -x http://proxy.example.org http://127.0.0.1/", "curl example.org", "curl localhost/x", "curl",
    "curl https://example.org/ https://example.com/", "curl file:///etc/shadow", "curl gopher://127.0.0.1/x",
    # curl reads [1-100000] as a hundred thousand pages, and {a,b} as two
    "curl 'http://localhost/[1-100000]'", "curl http://127.0.0.1:8080/a/[a-z].html", "curl 'http://[::1]/[1-9]'",
    "curl 'http://localhost/search?q=[1-9]'", "curl 'http://localhost/{a,b}'",
    "curl 'https://[1-9].example.org/'", "curl -A secret https://example.org/", "curl -b a=b https://example.org/",
    # programs that are never on the list
    "wget https://example.org/", "nc -l 80", "ssh host", "dig example.org", "traceroute example.org", "tcpdump -c 1",
]


@pytest.mark.parametrize("command", PASS)
def test_network_pass(command):
    verdict = classify(command, NO_LINKS)
    assert (verdict.tier, verdict.reason) == (Tier.READ_ONLY, f"{command.split()[0]} is on the read-only list.")
    assert verdict.argv == tuple(shlex.split(command))  # exactly as typed


@pytest.mark.parametrize("command", REFUSED)
def test_network_refused(command):
    verdict = classify(command, NO_LINKS)
    assert (verdict.tier, verdict.argv) == (Tier.DANGEROUS, None)
    assert "failed" not in verdict.reason  # refused by a rule, not by a crash in one


def test_the_reason_names_the_range():
    assert "[" in classify("curl 'http://localhost/[1-9]'", NO_LINKS).reason
