# stratum-examples

Worked labs for [vmboot](https://github.com/pyt3r/stratum-vmboot). Stratum is a local-first infrastructure platform for self-hosting, homelabs, and reproducible environments. Each directory is its own lab root, with its own inventory, guest overlay, and secrets.

The shared workflow is:

1. **Define** the lab in `vm/inventory.toml`, the guest overlay, and any lab Komodo actions.
2. **Provision** the VM with `vmboot host create`.
3. **Configure** Tailscale, Caddy, and the guest stack from that inventory.
4. **Deploy** the app. A one-VM lab deploys its own stacks when create finishes.
5. **Operate** the guest: open the app, stop and start, then delete when you are done.

| Example | What it boots |
| --- | --- |
| [01-personal-server](01-personal-server/) | One VM with Tailscale, Caddy, Komodo, Dozzle, and a notes app. Komodo is optional. |
| [02-multi-vm](02-multi-vm/) | `hub` is the Komodo core. `app` is a second guest that receives the notes stack. |
| [06-home-ops](06-home-ops/) | One VM with a house dashboard and simulated sensors. |
| [07-cold-chain](07-cold-chain/) | One VM with a refrigerated-shipment control tower. |

Start with the README in `01-personal-server`. It walks through the inventory, Tailscale, creating the VM, the notes app, and stop/start persistence.

Later examples, designed and not built yet:

| Example | What it will boot |
| --- | --- |
| `03` | Recovery and persistence: process crash, volume survival, stop/start, delete/create |
| `04` | A development environment: `sync = "mount"` on a dev guest, edit on the host, refresh in the guest |
| `05` | A private registry: registry VM, `image_source` and `vmboot_source` set to `registry`, publish a wheel and image locally |

These examples pin vmboot, the guest image, and the `stratum/agent` box. They do not publish images or cut releases. GitHub Actions renders each inventory and starts the app; it does not boot a VM.

## License

[MIT](LICENSE)
