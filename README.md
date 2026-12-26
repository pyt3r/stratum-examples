# stratum-examples

Worked labs for [vmboot](https://github.com/pyt3r/stratum-vmboot). Each directory is its own lab root, with its own inventory, guest overlay, and secrets.

| Example | What it boots |
| --- | --- |
| [01-cold-chain](01-cold-chain/) | One VM with Tailscale, Caddy, Komodo, Dozzle, and a refrigerated-shipment control tower |

Start with the README in that directory. It walks through Tailscale, the VM, the first Komodo action, and a crash drill.

These examples pin vmboot, the guest image, and the `stratum/agent` box. They do not publish images or cut releases. GitHub Actions renders each inventory and starts the app; it does not boot a VM.

## License

[MIT](LICENSE)
