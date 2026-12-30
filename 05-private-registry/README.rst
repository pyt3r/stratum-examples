Private Registry
================


A notes server whose image comes from a registry VM in this lab. The lab publishes its own wheel and image. stratvm stays on the public image, so this checkout does not need a sibling repo.

This is a StratVM lab: the inventory describes the environment, and stratvm recreates it.

This example boots **two** VMs: ``registry-registry`` and ``registry-app``. Each guest has its own Tailscale tag and OAuth client. There is no Komodo core.

.. code-block:: text

    laptop on the tailnet
            |
            | HTTPS
            +-- registry-registry  -> image registry, Python index
            |
            +-- registry-app       -> Caddy / -> notes
                                          ^
                                          |
                             notes:latest pulled from the registry


What you get
------------


Open ``https://registry-app.<tailnet>.ts.net/``.

- Add a note, edit it, and delete it.
- Notes stay in SQLite on the ``notes-data`` volume on ``registry-app``.
- The notes image is ``{registry}/{namespace}/notes:latest`` from this lab.

What you need
-------------


- Python 3.12 or newer
- Docker on this computer, for the image publish
- `uv <https://docs.astral.sh/uv/>`_ on this computer, for the wheel publish
- A Tailscale account
- Host tools from ``stratvm setup``, then ``stratvm doctor``

The CLI, guest image, and box are pinned to ``0.0.20261230034856``. Guests pull ``pyt3r/stratvm:0.0.20261230034856``. This lab does not publish stratvm.

1. Define the lab
-----------------


The inventory is the lab. The other files are the package, the image, and the notes stack.

+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Idea      | File                                                                                                                                                               |
+===========+====================================================================================================================================================================+
| Machines  | ``vm/inventory.toml`` names ``registry`` then ``app``, with ``registry_vm = "registry"`` and no ``core_vm``. Hostnames ``registry-registry`` and ``registry-app``. |
+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Network   | The same inventory holds ``tailnet`` and ``name_prefix``. Registry URLs and ``STRATVM_REGISTRY`` come from that tailnet name.                                      |
+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Artifacts | ``[[python]]`` is ``packages/notes``. ``[[images]]`` is ``web/notes``. The image installs that wheel.                                                              |
+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| Services  | ``vm/guest/stacks/notes/compose.yaml`` pulls ``${STRATVM_IMAGE_NOTES}``. Caddy on ``registry-app`` serves the app.                                                 |
+-----------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------+


Set ``tailnet`` under ``[tailscale]`` in ``vm/inventory.toml`` to your Tailscale tailnet name. It looks like ``tailxxxxxxx`` or ``example.ts.net`` without the ``.ts.net`` suffix. stratvm builds each hostname from ``name_prefix`` and the VM name, and derives the URLs from that hostname, ``tailnet``, and the Caddy routes.

The same file works on macOS and Linux. Settings the file leaves out use the stratvm defaults. Under ``[registry]``, ``source = "registry"`` puts the notes image on the lab registry, and ``stratvm_source = "public"`` keeps the stratvm guest image on Docker Hub. Run ``stratvm validate`` to check your edit.

2. Connect
----------


Each guest takes a Tailscale **OAuth client secret**.

#. Sign up at `tailscale.com <https://tailscale.com>`_ and install Tailscale on the computer that will run the VMs. Sign in. Enable MagicDNS and HTTPS certificates.
#. In Access controls, add both guest tags to ``tagOwners``:

   .. code-block:: json

       "tagOwners": {
         "tag:registry-registry": ["autogroup:admin"],
         "tag:registry-app": ["autogroup:admin"]
       }


#. Open Settings > Trust credentials and create two OAuth clients. Each client has **Devices > Core: write** and **Keys > Auth Keys: write**, limited to that guest's tag.
#. Save the client secrets:

   .. code-block:: bash

       mkdir -p secrets/vms/registry secrets/vms/app
       printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/registry/tailscale.env
       printf 'TS_AUTHKEY=tskey-client-...\n' > secrets/vms/app/tailscale.env


``secrets/`` is gitignored. The secrets stay on this machine.

From this directory, install the pinned CLI:

.. code-block:: bash

    python3.12 -m venv .venv
    .venv/bin/pip install -r requirements.txt


3. Create the registry
----------------------


.. code-block:: bash

    .venv/bin/stratvm create registry


The sidecar registers ``registry-registry``. Guest update starts the image registry and the Python index. Open ``https://registry-registry.<tailnet>.ts.net/`` to see the registry home page.

4. Publish the wheel and the image
----------------------------------


.. code-block:: bash

    .venv/bin/stratvm host publish python
    .venv/bin/stratvm host publish image


Publish python builds the notes wheel and copies it onto the registry. Publish image builds ``web/notes/Dockerfile`` with ``PACKAGE_INDEX_URL``, ``PACKAGE_VERSION``, and ``IMAGE_VERSION``, then pushes ``{registry}/registry/notes`` as the stamped tag and ``:latest``. Host Docker is required for that image publish. The Dockerfile installs the wheel from ``https://registry-registry.<tailnet>.ts.net/pypi/simple/``.

5. Create the app
-----------------


.. code-block:: bash

    .venv/bin/stratvm create app


The guest pulls ``registry-registry.<tailnet>.ts.net/registry/notes:latest``. Because this lab has no ``core_vm``, create starts the listed stack on ``app`` itself. Caddy on that guest serves the app. The compose file does not bind-mount the app source.

6. Use the server
-----------------


Open these URLs. ``stratvm status`` lists them while the VM is running:

- ``https://registry-app.<tailnet>.ts.net/``
- ``https://registry-registry.<tailnet>.ts.net/``

Add a note on the app. The registry home page lists the published image.

7. Operate
----------


Stop and start the app VM:

.. code-block:: bash

    .venv/bin/stratvm stop app
    .venv/bin/stratvm start app


A stop and start keeps the same disk and the same Tailscale identity. The note you added is still there.

Delete the VMs when you are finished:

.. code-block:: bash

    .venv/bin/stratvm delete app
    .venv/bin/stratvm delete registry


How it works
------------


Tailscale is the private door. The registry guest serves ``/v2/`` and ``/pypi/``. Render writes ``STRATVM_REGISTRY`` and ``STRATVM_IMAGE_NOTES`` from the tailnet name. The app compose file pulls that image. Caddy on the unmanaged app guest serves notes at ``/``.

+-----------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| What happened                     | What survives                                                                                                                                                                                                                  |
+===================================+================================================================================================================================================================================================================================+
| The notes container is recreated  | The ``notes-data`` volume on ``registry-app``.                                                                                                                                                                                 |
+-----------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| A VM stops and starts             | Same disk, same identity, same SQLite volume.                                                                                                                                                                                  |
+-----------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+
| A VM is deleted and created again | A new Tailscale device. stratvm removes the old device first, so the hostname stays. The notes volume is gone with ``registry-app``. Registry stores are snapshotted under ``build/registry/`` when the registry VM is deleted. |
+-----------------------------------+--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------+


Make it yours
-------------


Change ``packages/notes`` and ``web/notes``, publish again, then recreate the notes container on ``registry-app``. A hub VM is a later lab. This pass keeps the registry and the app.

Limits
------


This lab is one host and two VMs. stratvm will not place those VMs in a cloud account. CI renders this inventory and can import the package. It does not start the registry or publish.

The pinned CLI looks for a wheel filename that contains the stamped ``.dev`` version. Hatchling writes that version as ``.dev0``, so ``stratvm host publish python`` currently fails on this pin. Image publish needs that wheel on the registry first.
