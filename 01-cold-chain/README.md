# Cold Chain Control Tower

A depot dashboard for refrigerated shipments: vaccines, tuna, and gelato. Temperatures drift, alarms fire, and an operator acknowledges or reroutes. The useful part of the lab is that the board stays on one VM. A depot can keep watching reefers when the uplink drops. Headquarters still opens one HTTPS name on the tailnet.

This example boots **one** VM, `coldchain-hub`. Tailscale, Caddy, Komodo, and Dozzle share that VM's sidecar. The control tower is a Compose stack Komodo deploys onto the same Docker network. The app does not get its own tailnet device.

vmboot drives QEMU on macOS and libvirt on Linux. It does not create cloud instances. A later example can add a second VM, a second host, or a tighter tailnet policy. The same inventory shape is what those labs grow from.

```
laptop on the tailnet
        |
        | HTTPS
        v
   coldchain-hub
        |
        +-- Caddy /          -> Komodo
        +-- Caddy /dozzle    -> Dozzle
        +-- Caddy /tower/    -> control tower
        +-- Komodo           -> Periphery -> tower stack
```

## What you need

- [Vagrant](https://developer.hashicorp.com/vagrant/install)
- Python 3.12 or newer
- A Tailscale account
- macOS: `brew install qemu` and `vagrant plugin install vagrant-qemu --plugin-version 0.8.0`
- Linux: `sudo apt-get install -y qemu-system-x86 libvirt-daemon-system libvirt-clients`, membership in the `libvirt` group, and `vagrant plugin install vagrant-libvirt --plugin-version 0.12.2`

The CLI, guest image, and box are pinned to `0.0.20261223163806`. There is no image build, registry VM, or GHCR token in this lab. The app is standard-library Python mounted into `python:3.12.16-slim`.

## 1. Tailscale

1. Sign up at [tailscale.com](https://tailscale.com) and install Tailscale on the computer that will run the VM.
2. Sign in. Enable MagicDNS and HTTPS certificates in the admin console.
3. Copy the tailnet name. It looks like `tailxxxxxxx` or `example.ts.net` without the `.ts.net` suffix. Put that value in `vm/inventory.toml` as `tailnet`. The inventory URLs still say `replace-with-tailnet`; they are labels, and the guest hostname comes from `name_prefix` and the VM name.

On Linux, also set `hosts.local.platform` to `"linux"`.

## 2. OAuth client

The guest does not take a personal access token. It takes a Tailscale **OAuth client secret**.

1. In the Tailscale admin console, open Access controls and add the guest tag to `tagOwners`:

```json
"tagOwners": {
  "tag:coldchain-hub": ["autogroup:admin"]
}
```

2. Open Settings > Trust credentials and create an OAuth client with **Devices > Core: write** and **Keys > Auth Keys: write**, limited to `tag:coldchain-hub`.
3. Save the client secret in `secrets/vms/hub/tailscale.env`:

```bash
mkdir -p secrets/vms/hub
printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/hub/tailscale.env
```

`secrets/` is gitignored. The secret stays on this machine.

## 3. Install vmboot

From this directory:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## 4. Create the VM

```bash
.venv/bin/vmboot host create hub
```

The sidecar uses the OAuth client to mint a tagged auth key, registers `coldchain-hub` as a tailnet device, and stores that identity in a Docker volume. Later starts reuse the volume. vmboot writes the Komodo admin password into `secrets/vms/hub/komodo.env`.

`vmboot host render` writes `vm/machines/hub/profile.json` with absolute paths from this checkout. That file is generated and gitignored.

## 5. Deploy the tower

Open `https://coldchain-hub.<tailnet>.ts.net/`. Sign in as `admin` with `KOMODO_INIT_ADMIN_PASSWORD` from `secrets/vms/hub/komodo.env`.

A one-VM lab does not list the hub in `KOMODO_STACK_SERVERS`, so vmboot does not register the tower stack on create. Run the procedure **tower-deploy-and-check**. It creates the Komodo stack from `/etc/komodo/stacks/tower/compose.yaml`, deploys it, and waits until the container is healthy.

Then open:

- `https://coldchain-hub.<tailnet>.ts.net/tower/`
- `https://coldchain-hub.<tailnet>.ts.net/dozzle`

Dozzle shows the tower logs, including alarm lines. The tower stores events in SQLite on the `tower-data` volume.

## 6. Failure drill

Run **tower-recovery-drill**. It records the Tailscale device id, crashes the tower container, waits until Docker has restarted it to healthy, and checks that the device id did not change.

You can also press **Crash this container** on the tower page. Docker restarts the same service. Tailscale is not involved.

Then stop, start, and delete when you are done:

```bash
.venv/bin/vmboot host stop hub
.venv/bin/vmboot host start hub
.venv/bin/vmboot host delete hub
```

## Does a failure create a new Tailscale device?

| What failed | New Tailscale device? |
| --- | --- |
| The tower container crashes | No. Docker restarts the container. Tailscale is not involved. |
| The Tailscale container restarts | No. It reuses the saved identity. `netns-watch` restarts the containers that share its network. |
| The VM stops and starts | No. Same disk, same identity. |
| The VM is deleted and created again | Yes. vmboot removes the old device first, so the hostname stays `coldchain-hub`. |

## Files

| Path | Role |
| --- | --- |
| `vm/inventory.toml` | The profile you edit |
| `vm/guest/docker-admin/routes.Caddyfile` | Adds `/tower/` in front of Komodo |
| `vm/guest/stacks/tower/` | Compose file and app |
| `vm/machines/hub/overlay/komodo/actions.json` | Custom Komodo actions. `vmboot host render` overwrites `vm/guest/komodo/actions.json`, so the overlay is what the guest actually loads |

Custom actions: `tower-deploy`, `tower-status`, `tower-crash`, `tower-recovery-drill`, plus the generated `vmboot-pull-images-hub`.

## Limits

This lab is one host and one VM. Komodo, Caddy, and the app share one Tailscale sidecar, so every path on `coldchain-hub.<tailnet>.ts.net` is the same device. vmboot will not place that VM in a cloud account. Scaling out means another inventory VM, not a second process on this guest.
