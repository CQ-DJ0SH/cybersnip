# Enclosure

Two-part enclosure for the battery board Rev. 1.0, made for 3D printing: black, rounded corners, with the cybersnip
logo in grey and green set flush into the lid. The lid snaps onto the lower part and is
held by two screws.

> **Draft.** The enclosure has not been printed or fitted to a board yet. The parts are closed volumes and a collision
> check against the board, jacks, battery holder, button, antenna and pin header finds no overlap. Whether the snap fit
> holds and opens well has to be shown by a test print.

| Outside | Inside |
|---|---|
| <img src="preview.png" width="440" alt="Black enclosure with the two-colour logo on the lid and an RJ45 opening on the side"> | <img src="preview-inside.png" width="440" alt="Lower part with four posts, two of them with pins and two with screw holes, and the lid seen from inside with ribs for the battery holder and a snap ridge"> |

## Design

- 71.8 × 71.8 × 29.3 mm outside, corner radius 7.4 mm, walls 2.8 mm, chamfered top and bottom edges
- Lower part up to the top of the board, lid above it; the two parts overlap by 5 mm all round
- Snap fit on all four walls: the lid has ridges 0.8 mm high that engage in grooves in the rim of the lower part,
  one 40 mm long ridge on each wall without a jack and two 12 mm long ridges on each wall with a jack. The holding
  face is at 30° to the joint.
- Two screws M2.5 × 10 from below at two diagonal corners, through the lower part and the board into the posts of the
  lid (pilot hole 2.1 mm). They sit on the diagonal away from the antenna, 48 mm and 60 mm from it.
- The board lies between the posts of the lower part and the lid; at the other two corners pins of 2.3 mm diameter
  on the lower posts pass through the board holes
- A 10 mm wide notch in the joint on each wall without a jack to lever the lid off with a coin or a screwdriver
- One opening for each RJ45 jack; the LEDs of the jacks stay visible
- 3.6 mm hole above the reset button, to be pressed with a pen
- Four ribs under the lid keep the battery holder in place
- Logo 0.6 mm deep, flush with the lid: scissors, cable and "cyber" in grey, radio waves and "snip" in green

## Files

| File | Contents |
|---|---|
| [cybersnip-enclosure.3mf](cybersnip-enclosure.3mf) | All four bodies with colours, for multi-colour printing |
| [lower-part.stl](lower-part.stl) | Lower part, black, floor on the print bed |
| [lid-black.stl](lid-black.stl) | Lid, black, top face on the print bed |
| [lid-logo-grey.stl](lid-logo-grey.stl) | Logo inlay, grey, same position as the lid |
| [lid-logo-green.stl](lid-logo-green.stl) | Logo inlay, green, same position as the lid |
| [gen_enclosure.py](gen_enclosure.py) | Generator, all dimensions as parameters at the top |

## Printing

- The lid is printed top face down, so the logo is made in the first three layers (0.2 mm each). No supports needed.
- Either open the 3MF file, or load the three lid STL files, merge them and assign one extruder per body.
- The finest logo details are about 0.6 mm wide and need a 0.4 mm nozzle or smaller.

## Check before printing

- The battery holder dimensions (58.2 × 32 mm, top 20.6 mm above the board) come from the placeholder in the board
  layout. Measure the real holder; the ribs leave only 0.5 mm of play.
- The antenna and the SWD pin header are only about 0.3 mm away from the posts of the lid.
- The ridge height is the parameter `SNAP` in the script and the angle of the holding face is `SNAP_HOLD`; a smaller
  height or a larger angle makes the lid easier to open. At the groove the rim of the lower part is only 0.6 mm
  thick, so PETG is more forgiving than PLA.
- The pins are thin and can break if the board is tilted while it is put in.

## Generator

`gen_enclosure.py` needs `pip install manifold3d shapely fonttools numpy pillow`. The
wordmark is built from a font file that is not part of this repository, so the script cannot rebuild the logo without
it; the published files already contain the logo.

## License

[CERN Open Hardware Licence Version 2 – Permissive](../hardware/LICENSE) (CERN-OHL-P-2.0). The cybersnip name and logo
are not covered by this license.
