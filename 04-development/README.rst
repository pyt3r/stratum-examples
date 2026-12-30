Development
===========


A notes server whose guest mounts this checkout. Edit a file on the host, reload the page, and the guest already has the change.

This is a StratVM lab: the inventory describes the environment, and stratvm recreates it.

This example boots **one** VM, ``devlab-dev``. The app does not get its own tailnet device. Komodo stays on that VM, matching the first lab.

.. code-block:: text

    laptop on the tailnet
            |
            | HTTPS
            v
       devlab-dev
            |
            +-- Caddy /notes/  -> notes
            +-- Caddy /        -> Komodo
            +-- Caddy /dozzle  -> Dozzle
            +-- Komodo         -> Periphery -> notes stack
            |
            +-- 9p mount of this checkout at /work/stratvm


What you get
------------


Open ``https://devlab-dev.<tailnet>.ts.net/notes/``.

- Add a note, edit it, and delete it.
- Notes stay in SQLite on the ``notes-data`` volume.
- The notes page is the editable tree in ``vm/guest/stacks/notes/app/``.

What you need
-------------


- Python 3.12 or newer
- A Tailscale account
- Host tools from ``stratvm setup``, then ``stratvm doctor``

The CLI, guest image, and box are pinned to ``0.0.20261230034856``. There is no image build, registry VM, or GHCR token in this lab. The app is standard-library Python mounted into ``python:3.12.16-slim``.

1. Define the lab
-----------------


The inventory is the lab. The other files are the notes server.

+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Idea       | File                                                                                                                             |
+============+==================================================================================================================================+
| Machine    | ``vm/inventory.toml`` names one VM, ``dev``, with ``core_vm = "dev"`` and ``sync = "mount"``. Hostname ``devlab-dev``.           |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Network    | The same inventory holds ``tailnet`` and ``name_prefix``. The guest joins as ``devlab-dev`` with tag ``tag:devlab-dev``.         |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Services   | ``vm/guest/stacks/notes/`` is the Compose stack. ``vm/guest/docker-admin/routes.Caddyfile`` puts ``/notes/`` in front of Komodo. |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Operations | ``vm/komodo/actions.json`` adds ``notes-status`` and ``notes-redeploy``.                                                         |
+------------+----------------------------------------------------------------------------------------------------------------------------------+


Set ``tailnet`` under ``[tailscale]`` in ``vm/inventory.toml`` to your Tailscale tailnet name. It looks like ``tailxxxxxxx`` or ``example.ts.net`` without the ``.ts.net`` suffix. stratvm builds each hostname from ``name_prefix`` and the VM name, and derives the URLs from that hostname, ``tailnet``, and the Caddy routes.

The same file works on macOS and Linux. Settings the file leaves out use the stratvm defaults. Run ``stratvm validate`` to check your edit.

``sync = "mount"`` shares this lab tree with the guest over 9p. A per-VM overlay cannot be combined with that mount, so this lab keeps every guest file in ``vm/guest/``.

2. Connect
----------


The guest takes a Tailscale **OAuth client secret**.

#. Sign up at `tailscale.com <https://tailscale.com>`_ and install Tailscale on the computer that will run the VM. Sign in. Enable MagicDNS and HTTPS certificates.
#. In Access controls, add the guest tag to ``tagOwners``:

   .. code-block:: json

       "tagOwners": {
         "tag:devlab-dev": ["autogroup:admin"]
       }


#. Open Settings > Trust credentials and create an OAuth client with **Devices > Core: write** and **Keys > Auth Keys: write**, limited to ``tag:devlab-dev``.
#. Save the client secret in ``secrets/vms/dev/tailscale.env``:

   .. code-block:: bash

       mkdir -p secrets/vms/dev
       printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/dev/tailscale.env


``secrets/`` is gitignored. The secret stays on this machine.

From this directory, install the pinned CLI:

.. code-block:: bash

    python3.12 -m venv .venv
    .venv/bin/pip install -r requirements.txt


3. Create the VM
----------------


.. code-block:: bash

    .venv/bin/stratvm render
    .venv/bin/stratvm create dev


On macOS, QEMU attaches the 9p shares with a ``mounts`` provisioner. Create starts the VM without running provisioners, so if create stops because ``/opt/devlab-generated/bootstrap.env`` is missing, mount the shares and finish the guest update:

.. code-block:: bash

    (cd vm/machines/dev && vagrant provision --provision-with mounts)
    .venv/bin/stratvm update dev


The sidecar uses the OAuth client to mint a tagged auth key, registers ``devlab-dev`` as a tailnet device, and stores that identity in a Docker volume. Later starts reuse the volume. stratvm writes the Komodo admin password into ``secrets/vms/dev/komodo.env``. Because this lab has no other stack server, create also registers the notes stack on ``devlab-dev`` and deploys it.

``stratvm render`` writes ``vm/machines/dev/profile.json`` with absolute paths from this checkout. That file is generated and gitignored.

4. Edit on the host
-------------------


#. Create the VM.
#. Edit the lead sentence in ``vm/guest/stacks/notes/app/index.html`` on the host.
#. Assemble the mounted tree, then reload the page:

   .. code-block:: bash

       .venv/bin/stratvm render


The guest mounts ``build/guest/``. Render copies the host edit into that tree, and the guest already sees it. Reload ``https://devlab-dev.<tailnet>.ts.net/notes/``. The new sentence is on the page.

#. After an inventory change, run:

   .. code-block:: bash

       .venv/bin/stratvm render
       .venv/bin/stratvm update dev


Update skips rsync on a mounted guest. The guest already has the tree.

A Python change needs a container recreate, because the process loaded the old file. Reload is enough for the HTML page.

5. Operate
----------


Stop and start the VM:

.. code-block:: bash

    .venv/bin/stratvm stop dev
    .venv/bin/stratvm start dev


A stop and start keeps the same disk and the same Tailscale identity. On macOS, start does not remount the 9p shares. If the guest comes back without ``/opt/devlab-generated``, run the mounts provisioner and update again:

.. code-block:: bash

    (cd vm/machines/dev && vagrant provision --provision-with mounts)
    .venv/bin/stratvm update dev


Delete the VM when you are finished:

.. code-block:: bash

    .venv/bin/stratvm delete dev


How it works
------------


Tailscale is the private door. Caddy splits one HTTPS name into notes, Komodo, and Dozzle. Komodo deploys the notes stack onto this guest's Periphery. The guest work directory is a 9p mount of ``build/guest/``, which render assembles from stratvm's assets plus this lab's ``vm/guest/`` overlay. Compose bind-mounts ``/work/stratvm/stacks/notes/app`` into the notes container, so the assembled ``index.html`` is the file the next page load reads.

+-------------------------------------+------------------------------------------------------------------------------------------------------------------------------------------+
| What happened                       | What survives                                                                                                                            |
+=====================================+==========================================================================================================================================+
| You edit ``index.html`` on the host | Render copies it into the mounted tree. Reload the page.                                                                                 |
+-------------------------------------+------------------------------------------------------------------------------------------------------------------------------------------+
| You change the inventory            | Render, then update. Update skips rsync on this mounted guest.                                                                           |
+-------------------------------------+------------------------------------------------------------------------------------------------------------------------------------------+
| The VM stops and starts             | Same disk, same identity, same SQLite volume.                                                                                            |
+-------------------------------------+------------------------------------------------------------------------------------------------------------------------------------------+
| The VM is deleted and created again | A new Tailscale device. stratvm removes the old device first, so the hostname stays ``devlab-dev``. The notes volume is gone with the VM. |
+-------------------------------------+------------------------------------------------------------------------------------------------------------------------------------------+


Make it yours
-------------


Swap ``vm/guest/stacks/notes/`` for your own Compose service and keep the Caddy route. Keep guest files in ``vm/guest/`` while this VM uses ``sync = "mount"``.

Limits
------


This lab is one host and one VM. Komodo, Caddy, and the app share one Tailscale sidecar, so every path on ``devlab-dev.<tailnet>.ts.net`` is the same device. stratvm will not place that VM in a cloud account. CI can render this inventory. It does not need a live 9p mount.
