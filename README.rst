stratvm-examples
================

StratVM lets you run your own private cloud. Host the apps you choose, such as notes, photos, and private LLMs, on spare computers at home, a Linux server you rent, or a mix of both. These worked labs show what that platform enables, starting with a personal notes server. `stratvm <https://github.com/pyt3r/stratvm>`_ is the lifecycle CLI. Each directory is its own lab root, with its own inventory, guest overlay, and secrets.

A private server usually starts as a one-off VM, OS packages, remote access, Docker, and a rebuild from memory. Describe the environment once, then provision, connect, and deploy through a repeatable workflow.


.. badges

.. list-table::
    :stub-columns: 1
    :widths: 10 90

    * - tests
      - |build|

.. |build| image:: https://github.com/pyt3r/stratvm-examples/actions/workflows/validate.yml/badge.svg
    :alt: Build
    :target: `GitHub Actions`_

.. end badges

.. links

.. _GitHub Actions: https://github.com/pyt3r/stratvm-examples/actions

.. end links


The shared workflow is:

#. **Define** the lab in ``vm/inventory.toml``, the guest overlay, and any lab Komodo actions.
#. **Provision** the VM with ``stratvm create <vm>``.
#. **Configure** Tailscale, Caddy, and the guest stack from that inventory.
#. **Deploy** the app. A one-VM lab deploys its own stacks when create finishes.
#. **Operate** the guest: ``stratvm status``, ``stratvm open <vm>``, ``stratvm stop`` / ``stratvm start <vm>``, then ``stratvm delete <vm>`` when you are done.

``stratvm host create hub`` is the same command as ``stratvm create hub``. Lab-only internals such as ``stratvm host publish`` stay on the ``host`` path. Auth keys and tokens live in each lab's ``secrets/`` directory, which is gitignored. Inventory holds names, tags, and non-secret settings.

+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+
| Example                                                 | What it boots                                                                                      |
+=========================================================+====================================================================================================+
| `01-personal-server <01-personal-server/README.rst>`_   | One VM with Tailscale, Caddy, Komodo, Dozzle, and a notes app. Komodo is optional.                 |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+
| `02-multi-vm <02-multi-vm/README.rst>`_                 | ``hub`` is the Komodo core. ``app`` is a second guest that receives the notes stack.               |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+
| `03-recovery <03-recovery/README.rst>`_                 | One VM with a notes crash route, a named volume, and a recovery drill.                             |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+
| `04-development <04-development/README.rst>`_           | One VM with ``sync = "mount"``. Edit the notes page on the host and reload.                        |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+
| `05-private-registry <05-private-registry/README.rst>`_ | A registry VM and an app VM. The lab publishes its own notes wheel and image.                       |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+
| `06-home-ops <06-home-ops/README.rst>`_                 | One VM with a house dashboard and simulated sensors.                                               |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+
| `07-cold-chain <07-cold-chain/README.rst>`_             | One VM with a refrigerated-shipment control tower.                                                 |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+

Start with `01-personal-server/README.rst <01-personal-server/README.rst>`_. On macOS, install the CLI with ``brew install pyt3r/tap/stratvm``. Prepare the host with ``stratvm setup`` and ``stratvm doctor``, then follow that lab through the inventory, Tailscale, creating the VM, the notes app, and stop/start persistence. Guests are amd64 Debian. They run at full speed on Intel or AMD. On Apple Silicon, QEMU emulates that amd64 guest, so boot and app start are slower. The same box still boots. arm64 boxes are not supported.

Each inventory uses ``schema_version = 0`` and lists only what differs from the stratvm defaults. The same files work on macOS and Linux, and ``stratvm validate`` checks an inventory after you edit it.

These examples pin stratvm and the ``stratvm/agent`` box. Each guest runs a copy of the pinned CLI. Example ``05`` publishes its own notes wheel and image to the lab registry. The other labs do not publish images or cut releases. GitHub Actions validates and renders each inventory and starts the app; it does not boot a VM.

License
-------

`MIT <LICENSE>`_
