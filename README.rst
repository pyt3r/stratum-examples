stratum-examples
================

Worked labs for `vmboot <https://github.com/pyt3r/stratum-vmboot>`_. Stratum is a local-first infrastructure platform for self-hosting, homelabs, and reproducible environments. Each directory is its own lab root, with its own inventory, guest overlay, and secrets.


.. badges

.. list-table::
    :stub-columns: 1
    :widths: 10 90

    * - tests
      - |build| |coverage|

.. |build| image:: https://github.com/pyt3r/stratum-examples/actions/workflows/validate.yml/badge.svg
    :alt: Build
    :target: `GitHub Actions`_

.. |coverage| image:: https://img.shields.io/endpoint?url=https://pyt3r.github.io/stratum-examples/coverage.json
    :alt: Coverage
    :target: `GitHub Actions`_

.. end badges

.. links

.. _GitHub Actions: https://github.com/pyt3r/stratum-examples/actions

.. end links


The shared workflow is:

#. **Define** the lab in ``vm/inventory.toml``, the guest overlay, and any lab Komodo actions.
#. **Provision** the VM with ``vmboot host create``.
#. **Configure** Tailscale, Caddy, and the guest stack from that inventory.
#. **Deploy** the app. A one-VM lab deploys its own stacks when create finishes.
#. **Operate** the guest: open the app, stop and start, then delete when you are done.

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
| `05-private-registry <05-private-registry/README.rst>`_ | A registry VM and an app VM. The lab publishes its own notes wheel and image. vmboot stays public. |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+
| `06-home-ops <06-home-ops/README.rst>`_                 | One VM with a house dashboard and simulated sensors.                                               |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+
| `07-cold-chain <07-cold-chain/README.rst>`_             | One VM with a refrigerated-shipment control tower.                                                 |
+---------------------------------------------------------+----------------------------------------------------------------------------------------------------+

Start with `01-personal-server/README.rst <01-personal-server/README.rst>`_. It walks through the inventory, Tailscale, creating the VM, the notes app, and stop/start persistence.

These examples pin vmboot, the guest image, and the ``stratum/agent`` box. Example ``05`` publishes its own notes wheel and image to the lab registry. The other labs do not publish images or cut releases. GitHub Actions renders each inventory and starts the app; it does not boot a VM.

License
-------

`MIT <LICENSE>`_
