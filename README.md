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
| [03-recovery](03-recovery/) | One VM with a notes crash route, a named volume, and a recovery drill. |
| [04-development](04-development/) | One VM with `sync = "mount"`. Edit the notes page on the host and reload. |
| [05-private-registry](05-private-registry/) | A registry VM and an app VM. The lab publishes its own notes wheel and image. vmboot stays public. |
| [06-home-ops](06-home-ops/) | One VM with a house dashboard and simulated sensors. |
| [07-cold-chain](07-cold-chain/) | One VM with a refrigerated-shipment control tower. |

Start with the README in `01-personal-server`. It walks through the inventory, Tailscale, creating the VM, the notes app, and stop/start persistence.

These examples pin vmboot, the guest image, and the `stratum/agent` box. Example `05` publishes its own notes wheel and image to the lab registry. The other labs do not publish images or cut releases. GitHub Actions renders each inventory and starts the app; it does not boot a VM.

## License

[MIT](LICENSE)
