# Tiny Tapeout Project Renders

This repo contains the GDS renders for all user projects submitted to Tiny Tapeout since Tiny Tapeout 2. The renders are generated using [klayout](https://www.klayout.org/).

## Regenerating the renders

To regenerate the PNG files for a shuttle, run the following commands:

```bash
cd scripts
pip install -r requirements.txt
python render_projects.py <shuttle>
```

Where `<shuttle>` is the identifier of the shuttle (e.g. tt04).

You can also specify the scale of the render by passing the `--scale` argument. For example, to render the all the projects in shuttle tt04 at 2x scale, run:

```bash
python render_projects.py tt04 --scale 2
```

The chip ROM (`tt_um_chip_rom`) and micro tile container (`tt_um_microtile_group_*`) renders are cut out of the full-chip GDS, taken from the shuttle's `gds_url`. If the shuttle doesn't have a `gds_url` yet, pass the URL of a GitHub Actions workflow run whose `foundry_submission` artifact contains the chip GDS. This requires an authenticated GitHub CLI:

```bash
python render_projects.py ttsky26e --gds-workflow-run https://github.com/TinyTapeout/tinytapeout-sky-26e/actions/runs/46591458314
```

## License

The chip renders are licensed under the [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) license.