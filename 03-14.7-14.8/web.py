# Web version of Day 03: where the Sage cells and figures go.  See ../tex2html.py.

SAGE_PAGE = 'sage/day03.html'

# The two surfaces, the level curves and the Lagrange picture are shown by Sage cells instead.
FIGS = {1: 'skip', 2: 'skip', 5: 'skip'}

REPLACE = [
    ('In Figure~\\ref{fig:lag} these are', 'In the plots these are'),
]

# Example number (in order of appearance) -> figure and Sage cells.
# Cells are numbered in the order they appear in SAGE_PAGE.
EXAMPLES = {
    1: {
        'before': [
            (1, ''),
        ],
    },
    2: {
        'before': [
            (2, ''),
        ],
    },
    3: {
        'before': [
            (3, 'The graph, with the critical points in red.'),
        ],
        'after': [
            (4, 'The level curves. The curve \\(f=1\\) through the saddle point is drawn in red.'),
            (5, 'The test at each critical point.'),
        ],
    },
    4: {
        'after': [
            (6, 'The critical points are found numerically, and then the test is applied.'),
            (7, 'The graph and the level curves, with the critical points in red.'),
        ],
    },
    7: {
        'fig': 3,
        'after': [
            (8, 'The graph over the rectangle, with the graph over each side of the boundary drawn as a thick curve.'),
        ],
    },
    8: {
        'fig': 4,
        'after': [
            (9, 'The graph over the triangle, with the graph over each side drawn as a thick curve.'),
        ],
    },
    9: {
        'before': [
            (10, 'Move the level \\(c\\). The level curve \\(f=c\\) (blue) meets the constraint (red) for \\(c\\) between the minimum and the maximum, and it is tangent to the constraint at the extreme values.'),
        ],
        'after': [
            (11, 'Move a point around the constraint. The arrows show the directions of \\(\\nabla f\\) (blue) and \\(\\nabla g\\) (red), and the blue curve is the level curve of \\(f\\) through the point. The gradients are parallel exactly where the level curve is tangent to the constraint.'),
            (12, 'The same problem in three dimensions. The red curve is the part of the graph of \\(f\\) that lies over the circle, and the constrained extrema are its highest and lowest points. The lowest point of the whole surface over the disk is at the origin.'),
            (13, 'The height of the red curve as a function of the angle.'),
        ],
    },
    10: {
        'before': [
            (14, ''),
        ],
        'after': [
            (15, ''),
        ],
    },
    12: {
        'after': [
            (16, 'Move the squared distance \\(d^2\\). The level surface of \\(f\\) is a sphere centered at \\((3,1,-1)\\), and it is tangent to the constraint sphere at the closest point (\\(d^2\\approx 1.73\\)) and at the farthest point (\\(d^2\\approx 28.27\\)).'),
        ],
    },
    14: {
        'after': [
            (17, 'The level surfaces of \\(f\\) are parallel planes. Move the level \\(c\\) until the plane \\(f=c\\) (blue) just touches the curve of intersection (black).'),
            (18, 'The value of \\(f\\) along the curve of intersection, as a function of the angle around the cylinder.'),
        ],
    },
}
