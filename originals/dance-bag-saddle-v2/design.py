"""Generate the garment-rack saddle and thumb screw. Dimensions in mm.

Requires numpy, shapely, trimesh, mapbox-earcut, scipy, and manifold3d.
Run this file from any directory to regenerate the adjacent STLs.
"""
from pathlib import Path

import numpy as np
import trimesh
from shapely import affinity
from shapely.geometry import Polygon, box


RAIL_WIDTH = 26.46  # Width from the fit-test caliper photo.
RAIL_HEIGHT = 29.85  # Larger of the two fit-test height readings.
RAIL_CLEARANCE = 0.79  # Also clears the earlier 27.07 mm width in CAD.
ROOF = 11.0
POST_WIDTH = 4.6
TONGUE_T = 5.4
SOCKET_CLEARANCE = 0.40  # Total along each axis.
SOCKET_DEPTH = 8.2


def extrude(profile, height):
    return trimesh.creation.extrude_polygon(profile, height, engine="earcut")


def block(extents, center):
    return trimesh.creation.box(extents=extents).apply_translation(center)


def centered_box(w, h):
    return box(-w / 2, -h / 2, w / 2, h / 2)


SADDLE_LENGTH = 44.0
SIDE_DEPTH = 28.5
FRONT_WALL = 6.5
REAR_WALL = 10.4
RAIL_HALF = (RAIL_WIDTH + RAIL_CLEARANCE) / 2
OUTSIDE_WIDTH = 2 * RAIL_HALF + FRONT_WALL + REAR_WALL


THREAD_PITCH = 2.50
THREAD_CORE = 3.20
THREAD_CREST = 4.38
SCREW_Z = ROOF + RAIL_HEIGHT / 2


def thread_mesh(length, fit=0.0, fade=False):
    """Vertically printable coarse thread, with tapered starts on the screw."""
    count = 96
    angles = np.arange(count) * (2 * np.pi / count)
    steps = int(np.ceil(length / 0.075))
    heights = np.linspace(0, length, steps + 1)
    phase = np.abs((heights[:, None] / THREAD_PITCH - angles / (2 * np.pi) + 0.5) % 1 - 0.5)
    ridge = np.clip((0.43 + fit * 0.14 - phase) / 0.32, 0, 1)
    if fade:
        ridge *= np.clip(np.minimum(heights - 0.5, length - heights - 0.7) / 1.65, 0, 1)[:, None]
    radii = THREAD_CORE + fit + (THREAD_CREST - THREAD_CORE) * ridge
    vertices = np.column_stack(((radii * np.cos(angles)).ravel(),
                                (radii * np.sin(angles)).ravel(),
                                np.repeat(heights, count)))
    vertices = np.vstack((vertices, [[0, 0, 0], [0, 0, length]]))
    lower_center, upper_center = len(vertices) - 2, len(vertices) - 1
    side = []
    for row in range(steps):
        for i in range(count):
            a, b = row * count + i, row * count + (i + 1) % count
            side.extend([(a, b, b + count), (a, b + count, a + count)])
    for i in range(count):
        j = (i + 1) % count
        side.extend([(lower_center, j, i), (upper_center, steps * count + i, steps * count + j)])
    return trimesh.Trimesh(vertices=vertices, faces=side, process=False)


def thumb_screw():
    angles = np.linspace(0, 2*np.pi, 200, endpoint=False)
    radii = 8.15 + 0.50 * np.cos(8 * angles)
    knob = extrude(Polygon(np.column_stack((radii*np.cos(angles), radii*np.sin(angles)))), 4.1)
    return trimesh.boolean.union([knob, thread_mesh(17.0, fade=True).apply_translation([0, 0, 4.0])])


def rear_screw_voids():
    # The printed screw approaches the integrated thread from the back.
    # Relieve the upper sector for unsupported printing of the horizontal bore.
    inner_y = RAIL_HALF - 0.20
    outer_y = RAIL_HALF + REAR_WALL + 0.20
    length = outer_y - inner_y
    threaded_cut = thread_mesh(length, fit=0.38)
    threaded_cut.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2, [1, 0, 0]))
    threaded_cut.apply_translation([0, inner_y, SCREW_Z])

    roof = Polygon([
        (-3.42, SCREW_Z + 1.3), (3.42, SCREW_Z + 1.3),
        (3.42, SCREW_Z + 3.42), (0, SCREW_Z + 6.84), (-3.42, SCREW_Z + 3.42),
    ])
    relief = extrude(roof, length)
    relief.vertices = relief.vertices[:, [0, 2, 1]]
    relief.invert()
    relief.apply_translation([0, inner_y, 0])
    return [threaded_cut, relief]


def case_outline():
    plan = centered_box(SADDLE_LENGTH - 6, OUTSIDE_WIDTH - 6).buffer(3, quad_segs=14)
    return affinity.translate(plan, yoff=(REAR_WALL - FRONT_WALL) / 2)


def vertical_channel(height, lid):
    half = RAIL_HALF
    channel_profile = Polygon([
        (-half, lid), (half, lid),
        (half, height - 1.45), (half + 1.45, height),
        (half + 1.45, height + 1), (-half - 1.45, height + 1),
        (-half - 1.45, height), (-half, height - 1.45),
    ])
    channel = extrude(channel_profile, SADDLE_LENGTH + 2)
    channel.vertices = channel.vertices[:, [2, 0, 1]]
    return channel.apply_translation([-(SADDLE_LENGTH + 2) / 2, 0, 0])


def trim_print_edge(height):
    """Ease the visible perimeter with a small 45-degree bevel."""
    outline = case_outline()
    inset = outline.buffer(-0.72)
    lower = np.column_stack((np.array(inset.exterior.coords[:-1]), np.zeros(len(inset.exterior.coords)-1)))
    upper = np.column_stack((np.array(outline.exterior.coords[:-1]), np.full(len(outline.exterior.coords)-1, 0.72)))
    foot = trimesh.convex.convex_hull(np.vstack((lower, upper)))
    walls = extrude(outline, height - 0.71).apply_translation([0, 0, 0.71])
    return trimesh.boolean.union([foot, walls])


def saddle():
    """A drop-on saddle that lifts straight off, printed with its lid down."""
    height = ROOF + SIDE_DEPTH
    body = trim_print_edge(height)
    slot_w = POST_WIDTH + SOCKET_CLEARANCE
    slot_t = TONGUE_T + SOCKET_CLEARANCE
    slot = block([slot_w, slot_t, SOCKET_DEPTH + 1], [0, 0, (SOCKET_DEPTH - 1) / 2])
    mouth = []
    for z, flare in [(-0.05, 0.6), (0.55, 0)]:
        ring = centered_box(slot_w + 2 * flare, slot_t + 2 * flare)
        mouth.extend((x, y, z) for x, y in list(ring.exterior.coords)[:-1])
    channel = vertical_channel(height, ROOF)
    return trimesh.boolean.difference([body, channel, slot, trimesh.convex.convex_hull(np.asarray(mouth)), *rear_screw_voids()])



if __name__ == "__main__":
    for filename, mesh in [("saddle-v2.stl", saddle()), ("thumb-screw.stl", thumb_screw())]:
        assert mesh.is_volume and mesh.body_count == 1
        mesh.export(Path(__file__).with_name(filename))
