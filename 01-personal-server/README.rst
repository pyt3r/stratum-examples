Personal Server
===============


A private notes server on one VM. Tailscale, Caddy, Komodo, and Dozzle share that VM. The notes app is already up when ``stratvm create hub`` finishes.

This is a StratVM lab: the inventory describes the environment, and stratvm recreates it.

This example boots **one** VM, ``personal-hub``. The app does not get its own tailnet device.

.. code-block:: text

    laptop on the tailnet
            |
            | HTTPS
            v
       personal-hub
            |
            +-- Caddy /notes/  -> notes
            +-- Caddy /        -> Komodo
            +-- Caddy /dozzle  -> Dozzle
            +-- Komodo         -> Periphery -> notes stack


What you get
------------


Open ``https://personal-hub.<tailnet>.ts.net/notes/``.

- Add a note, edit it, and delete it.
- Notes stay in SQLite on the ``notes-data`` volume.
- The page is the notes UI. It does not probe Komodo or simulate another domain.

What you need
-------------


- Python 3.12 or newer
- A Tailscale account
- Host tools from ``stratvm setup``, then ``stratvm doctor``

Prepare the host with a current CLI. On macOS, install it with Homebrew. ``pipx install stratvm`` and ``uv tool install stratvm`` are the Python install paths. ``stratvm setup`` installs Vagrant and the hypervisor tools. ``stratvm doctor`` checks them. Setup does not write the guest Tailscale secret.

.. code-block:: bash

    brew install pyt3r/tap/stratvm
    stratvm setup
    stratvm doctor

The CLI, guest image, and box are pinned to ``0.0.20261230034856``. There is no image build, registry VM, or GHCR token in this lab. The app is standard-library Python mounted into ``python:3.12.16-slim``.

1. Define the lab
-----------------


The inventory is the lab. The other files are the notes server.

+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Idea       | File                                                                                                                             |
+============+==================================================================================================================================+
| Machine    | ``vm/inventory.toml`` names one VM, ``hub``, with ``core_vm = "hub"``. Hostname ``personal-hub``.                                |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Network    | The same inventory holds ``tailnet`` and ``name_prefix``. The guest joins as ``personal-hub`` with tag ``tag:personal-hub``.     |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Services   | ``vm/guest/stacks/notes/`` is the Compose stack. ``vm/guest/docker-admin/routes.Caddyfile`` puts ``/notes/`` in front of Komodo. |
+------------+----------------------------------------------------------------------------------------------------------------------------------+
| Operations | ``vm/komodo/actions.json`` adds ``notes-status`` and ``notes-redeploy``.                                                         |
+------------+----------------------------------------------------------------------------------------------------------------------------------+


Set ``tailnet`` under ``[tailscale]`` in ``vm/inventory.toml`` to your Tailscale tailnet name. It looks like ``tailxxxxxxx`` or ``example.ts.net`` without the ``.ts.net`` suffix. stratvm builds each hostname from ``name_prefix`` and the VM name, and derives the URLs from that hostname, ``tailnet``, and the Caddy routes.

The same file works on macOS and Linux. Settings the file leaves out use the stratvm defaults. Run ``stratvm validate`` to check your edit.

2. Connect
----------


The guest takes a Tailscale **OAuth client secret**.

#. Sign up at `tailscale.com <https://tailscale.com>`_ and install Tailscale on the computer that will run the VM. Sign in. Enable MagicDNS and HTTPS certificates.
#. In Access controls, add the guest tag to ``tagOwners``:

   .. code-block:: json

       "tagOwners": {
         "tag:personal-hub": ["autogroup:admin"]
       }


#. Open Settings > Trust credentials and create an OAuth client with **Devices > Core: write** and **Keys > Auth Keys: write**, limited to ``tag:personal-hub``.
#. Save the client secret in ``secrets/vms/hub/tailscale.env``:

   .. code-block:: bash

       mkdir -p secrets/vms/hub
       printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/hub/tailscale.env


``secrets/`` is gitignored. The secret stays on this machine.

From this directory, install the pinned CLI:

.. code-block:: bash

    python3.12 -m venv .venv
    .venv/bin/pip install -r requirements.txt


3. Create the VM
----------------


.. code-block:: bash

    .venv/bin/stratvm create hub


The sidecar uses the OAuth client to mint a tagged auth key, registers ``personal-hub`` as a tailnet device, and stores that identity in a Docker volume. Later starts reuse the volume. stratvm writes the Komodo admin password into ``secrets/vms/hub/komodo.env``. Because this lab has no other stack server, create also registers the notes stack on ``personal-hub`` and deploys it.

``stratvm render`` writes ``vm/machines/hub/profile.json`` with absolute paths from this checkout. That file is generated and gitignored.

4. Use the server
-----------------


Open these URLs. ``stratvm status`` lists them while the VM is running:

- ``https://personal-hub.<tailnet>.ts.net/notes/``
- ``https://personal-hub.<tailnet>.ts.net/``
- ``https://personal-hub.<tailnet>.ts.net/dozzle``

Add a note on ``/notes/``. Sign in to Komodo as ``admin`` with ``KOMODO_INIT_ADMIN_PASSWORD`` from ``secrets/vms/hub/komodo.env``. Run **notes-status** if you want the same health check from Komodo. Dozzle shows the notes logs.

5. Operate
----------


Show the lab, then stop and start the VM:

.. code-block:: bash

    .venv/bin/stratvm status
    .venv/bin/stratvm stop hub
    .venv/bin/stratvm start hub


A stop and start keeps the same disk and the same Tailscale identity. The note you added is still there.

Delete the VM when you are finished:

.. code-block:: bash

    .venv/bin/stratvm delete hub


How it works
------------


Tailscale is the private door. Caddy splits one HTTPS name into notes, Komodo, and Dozzle. Komodo deploys the notes stack onto this guest's Periphery. Dozzle shows the logs. SQLite lives on the ``notes-data`` volume, so a container recreate keeps the notes.

+-------------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------+
| What happened                       | What survives                                                                                                                              |
+=====================================+============================================================================================================================================+
| The notes container is recreated    | The ``notes-data`` volume. Tailscale is not involved.                                                                                      |
+-------------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------+
| The Tailscale container restarts    | It reuses the saved identity. ``netns-watch`` restarts the containers that share its network.                                              |
+-------------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------+
| The VM stops and starts             | Same disk, same identity, same SQLite volume.                                                                                              |
+-------------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------+
| The VM is deleted and created again | A new Tailscale device. stratvm removes the old device first, so the hostname stays ``personal-hub``. The notes volume is gone with the VM. |
+-------------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------+


Make it yours
-------------


Swap ``vm/guest/stacks/notes/`` for your own Compose service, keep the Caddy route, and add Komodo actions in ``vm/komodo/actions.json``. A second VM is another ``[[vms]]`` block. Once another guest can take stacks, stratvm deploys those stacks there and leaves the core VM as the control plane.

Notes without Komodo
--------------------


The default inventory keeps ``core_vm = "hub"`` so this first server includes Komodo and Dozzle. Drop that line when you only want the notes server.

#. Remove ``core_vm = "hub"`` from ``vm/inventory.toml``.
#. Copy ``vm/guest/docker-admin/routes-notes.Caddyfile`` over ``vm/guest/docker-admin/routes.Caddyfile``. ``/`` and ``/notes/`` then both open the notes app.
#. Delete ``vm/komodo/actions.json``.

Create still brings the notes app up. A guest with no ``core_vm`` starts the listed stacks itself. Open ``https://personal-hub.<tailnet>.ts.net/`` or ``/notes/``.

Limits
------


This lab is one host and one VM. Komodo, Caddy, and the app share one Tailscale sidecar, so every path on ``personal-hub.<tailnet>.ts.net`` is the same device. stratvm will not place that VM in a cloud account.
