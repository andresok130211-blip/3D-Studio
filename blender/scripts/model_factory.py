"""Procedural model templates for Cloud 3D Studio.

This is deterministic geometry generation, not an online generative-AI service.
"""
import bpy
import math


def mat(name, color, metallic=0.0, roughness=0.38):
    material = bpy.data.materials.new(name=name)
    material.diffuse_color = (*color, 1.0)
    material.use_nodes = True
    shader = material.node_tree.nodes.get("Principled BSDF")
    if shader:
        shader.inputs["Base Color"].default_value = (*color, 1.0)
        shader.inputs["Metallic"].default_value = metallic
        shader.inputs["Roughness"].default_value = roughness
    return material


def cube(name, location, scale, material, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(material)
    if bevel:
        mod = obj.modifiers.new("Soft manufactured edges", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return obj


def cylinder(name, location, radius, depth, material, rotation=(0, 0, 0), vertices=48):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices, radius=radius, depth=depth,
        location=location, rotation=rotation
    )
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(material)
    for face in obj.data.polygons:
        face.use_smooth = True
    return obj


def sphere(name, location, scale, material):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=48, ring_count=24, location=location
    )
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    obj.data.materials.append(material)
    for face in obj.data.polygons:
        face.use_smooth = True
    return obj


def cone(name, location, radius1, radius2, depth, material, rotation=(0, 0, 0)):
    bpy.ops.mesh.primitive_cone_add(
        vertices=48, radius1=radius1, radius2=radius2, depth=depth,
        location=location, rotation=rotation
    )
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(material)
    for face in obj.data.polygons:
        face.use_smooth = True
    return obj


def torus(name, location, major, minor, material, rotation=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(
        major_segments=64, minor_segments=16, major_radius=major,
        minor_radius=minor, location=location, rotation=rotation
    )
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(material)
    for face in obj.data.polygons:
        face.use_smooth = True
    return obj


def detect_type(prompt):
    p = (prompt or "").lower()
    groups = {
        "aircraft": ("самол", "авиа", "aircraft", "airplane", "plane", "jet"),
        "building": ("здани", "дом", "башн", "небоскр", "терминал", "building", "house", "tower", "airport"),
        "car": ("машин", "автомоб", "car", "vehicle", "sedan"),
        "ship": ("кораб", "судн", "яхт", "ship", "boat", "yacht"),
        "tree": ("дерев", "сосна", "елк", "tree", "pine"),
        "drone": ("дрон", "квадрокоптер", "беспилот", "drone", "quadcopter", "uav"),
        "furniture": ("стул", "кресл", "диван", "мебел", "chair", "sofa", "furniture", "desk", "стол"),
        "robot": ("робот", "андроид", "robot", "android", "mech"),
        "train": ("поезд", "локомотив", "вагон", "train", "locomotive", "railway"),
        "rocket": ("ракета", "космический корабль", "rocket", "spacecraft"),
        "wind_turbine": ("ветряк", "ветрогенератор", "ветряная турбина", "wind turbine", "turbine"),
        "product": ("телефон", "гаджет", "продукт", "product", "phone", "speaker", "device"),
    }
    for kind, words in groups.items():
        if any(word in p for word in words):
            return kind
    return "product"


def palette(style):
    style = (style or "realistic").lower()
    if style in ("colorful", "яркий", "яркая", "цветной"):
        return {
            "body": mat("Model | vivid enamel", (0.04, 0.38, 0.78), 0.35, 0.24),
            "accent": mat("Model | bright accent", (1.0, 0.32, 0.055), 0.25, 0.28),
            "glass": mat("Model | blue glass", (0.025, 0.16, 0.23), 0.55, 0.12),
            "dark": mat("Model | dark rubber", (0.018, 0.022, 0.03), 0.05, 0.65),
            "light": mat("Model | warm light", (0.92, 0.88, 0.72), 0.15, 0.3),
        }
    if style in ("minimal", "минимализм", "минималистичный"):
        return {
            "body": mat("Model | porcelain", (0.72, 0.76, 0.8), 0.18, 0.3),
            "accent": mat("Model | graphite accent", (0.12, 0.15, 0.19), 0.55, 0.28),
            "glass": mat("Model | smoked glass", (0.035, 0.06, 0.085), 0.5, 0.14),
            "dark": mat("Model | dark details", (0.04, 0.045, 0.05), 0.1, 0.55),
            "light": mat("Model | soft white", (0.92, 0.94, 0.98), 0.1, 0.3),
        }
    if style in ("industrial", "индустриальный", "технический"):
        return {
            "body": mat("Model | industrial alloy", (0.34, 0.39, 0.43), 0.72, 0.3),
            "accent": mat("Model | safety orange", (0.95, 0.24, 0.035), 0.25, 0.34),
            "glass": mat("Model | industrial glass", (0.018, 0.095, 0.13), 0.6, 0.12),
            "dark": mat("Model | rubber", (0.025, 0.03, 0.035), 0.05, 0.62),
            "light": mat("Model | indicator", (0.95, 0.78, 0.35), 0.2, 0.25),
        }
    return {
        "body": mat("Model | premium alloy", (0.42, 0.52, 0.62), 0.68, 0.24),
        "accent": mat("Model | copper detail", (0.78, 0.25, 0.075), 0.62, 0.25),
        "glass": mat("Model | tinted glazing", (0.018, 0.09, 0.14), 0.55, 0.12),
        "dark": mat("Model | rubber and trim", (0.018, 0.022, 0.028), 0.08, 0.58),
        "light": mat("Model | ceramic", (0.86, 0.89, 0.92), 0.18, 0.28),
    }


def build_aircraft(m):
    # Longitudinal axis is X; nose points toward -X.
    cylinder("Fuselage", (0, 0, 0.55), 0.34, 4.4, m["body"], (0, math.pi / 2, 0), 64)
    sphere("Nose", (-2.18, 0, 0.55), (0.48, 0.34, 0.34), m["light"])
    cube("Main wing", (0.05, 0, 0.34), (1.45, 5.5, 0.12), m["body"], 0.045)
    cube("Horizontal tail", (1.72, 0, 0.72), (0.62, 2.0, 0.09), m["accent"], 0.035)
    cube("Vertical tail", (1.78, 0, 1.02), (0.58, 0.10, 0.72), m["accent"], 0.035)
    for y in (-1.18, 1.18):
        cylinder("Engine nacelle", (-0.2, y, 0.02), 0.27, 1.05, m["accent"], (0, math.pi / 2, 0))
        cylinder("Engine intake", (-0.735, y, 0.02), 0.205, 0.018, m["dark"], (0, math.pi / 2, 0))
    sphere("Cockpit glazing", (-1.55, 0, 0.82), (0.42, 0.25, 0.17), m["glass"])
    for x in (-0.8, -0.25, 0.3, 0.85, 1.35):
        for y in (-0.33, 0.33):
            sphere("Cabin window", (x, y, 0.65), (0.07, 0.025, 0.055), m["glass"])


def build_building(m):
    cube("Main architectural volume", (0, 0, 1.35), (3.3, 2.5, 2.7), m["body"], 0.06)
    cube("Roof crown", (0, 0, 2.76), (3.45, 2.62, 0.16), m["accent"], 0.035)
    for floor in range(4):
        z = 0.45 + floor * 0.58
        for x in (-1.18, -0.62, -0.06, 0.50, 1.06):
            cube("Facade glazing", (x, -1.258, z), (0.34, 0.025, 0.31), m["glass"], 0.012)
    cube("Entrance canopy", (0, -1.48, 0.28), (1.15, 0.62, 0.12), m["accent"], 0.035)
    for x in (-0.34, 0.34):
        cube("Entrance glass", (x, -1.265, 0.45), (0.28, 0.025, 0.72), m["glass"], 0.012)
    for x in (-1.45, 1.45):
        cube("Side architectural fin", (x, 0, 1.45), (0.12, 2.58, 2.9), m["accent"], 0.025)


def build_car(m):
    cube("Lower vehicle body", (0, 0, 0.62), (3.7, 1.55, 0.62), m["body"], 0.22)
    cube("Cabin", (0.28, 0, 1.12), (1.9, 1.32, 0.72), m["glass"], 0.24)
    cube("Roof panel", (0.28, 0, 1.49), (1.35, 1.22, 0.08), m["accent"], 0.035)
    for x in (-1.18, 1.18):
        for y in (-0.82, 0.82):
            torus("Rubber tire", (x, y, 0.43), 0.29, 0.12, m["dark"], (math.pi / 2, 0, 0))
            cylinder("Wheel hub", (x, y * 1.015, 0.43), 0.19, 0.08, m["light"], (math.pi / 2, 0, 0))
    for y in (-0.52, 0.52):
        cube("Headlamp", (-1.87, y, 0.72), (0.035, 0.24, 0.16), m["light"], 0.025)
        cube("Tail lamp", (1.87, y, 0.72), (0.035, 0.24, 0.16), m["accent"], 0.025)


def build_ship(m):
    # A faceted but closed hull assembled from a tapered lower volume.
    cube("Ship deck", (0, 0, 0.48), (4.2, 1.25, 0.42), m["body"], 0.12)
    cone("Lower hull", (0.15, 0, 0.13), 0.78, 0.52, 1.15, m["accent"], (math.pi, 0, math.pi / 2))
    cube("Bridge", (0.55, 0, 1.05), (1.0, 0.9, 0.82), m["light"], 0.08)
    cube("Bridge windows", (0.02, -0.46, 1.18), (0.62, 0.025, 0.24), m["glass"], 0.015)
    cylinder("Radar mast", (0.55, 0, 1.72), 0.035, 0.55, m["dark"])
    for x in (-0.9, -0.25):
        cube("Cargo module", (x, 0, 0.94), (0.58, 0.78, 0.48), m["accent"], 0.035)


def build_tree(m):
    cylinder("Tree trunk", (0, 0, 0.7), 0.14, 1.4, m["accent"])
    for z, radius in ((1.25, 0.95), (1.95, 0.72), (2.55, 0.48)):
        cone("Evergreen crown", (0, 0, z), radius, 0.04, 1.25, m["body"])


def build_drone(m):
    # Compact quadcopter with four guarded rotors and a camera gimbal.
    cube("Drone central chassis", (0, 0, 0.72), (0.72, 0.62, 0.28), m["body"], 0.13)
    sphere("Drone nose sensor", (-0.38, 0, 0.68), (0.12, 0.19, 0.12), m["glass"])
    for x in (-0.72, 0.72):
        for y in (-0.72, 0.72):
            cube("Rotor arm", (x * 0.52, y * 0.52, 0.72), (0.95, 0.12, 0.10), m["accent"], 0.045)
            cylinder("Motor", (x, y, 0.78), 0.13, 0.16, m["dark"])
            torus("Rotor guard", (x, y, 0.91), 0.34, 0.025, m["light"])
            cube("Landing skid", (x * 0.72, y * 0.72, 0.32), (0.10, 0.10, 0.55), m["dark"], 0.035)
    sphere("Camera gimbal", (-0.12, 0, 0.43), (0.17, 0.18, 0.13), m["accent"])
    sphere("Camera lens", (-0.27, -0.02, 0.43), (0.035, 0.09, 0.09), m["glass"])


def build_furniture(m):
    # A simple upholstered chair with a curved-looking back assembled from padded volumes.
    cube("Seat cushion", (0, 0, 0.92), (1.25, 1.15, 0.22), m["body"], 0.12)
    cube("Chair back", (0, 0.48, 1.65), (1.25, 0.20, 1.35), m["body"], 0.14)
    for x in (-0.48, 0.48):
        cube("Front chair leg", (x, -0.43, 0.43), (0.10, 0.10, 0.88), m["accent"], 0.035)
        cube("Rear chair leg", (x, 0.43, 0.43), (0.10, 0.10, 0.88), m["accent"], 0.035)
        cube("Arm rest support", (x * 1.12, 0.02, 1.15), (0.10, 0.10, 0.55), m["accent"], 0.035)
        cube("Arm rest", (x * 1.12, -0.02, 1.45), (0.18, 0.95, 0.12), m["body"], 0.055)


def build_robot(m):
    # Friendly display robot assembled from clearly separated mechanical parts.
    cube("Robot torso", (0, 0, 1.25), (0.95, 0.58, 0.95), m["body"], 0.18)
    sphere("Robot head", (0, -0.02, 2.05), (0.48, 0.43, 0.42), m["light"])
    cube("Robot face display", (0, -0.405, 2.06), (0.55, 0.035, 0.22), m["glass"], 0.06)
    for x in (-0.14, 0.14):
        sphere("Robot eye", (x, -0.43, 2.08), (0.045, 0.025, 0.045), m["light"])
    for x in (-0.62, 0.62):
        cylinder("Robot shoulder", (x, 0, 1.55), 0.17, 0.24, m["accent"], (0, math.pi / 2, 0))
        cube("Robot upper arm", (x * 1.18, 0, 1.22), (0.20, 0.24, 0.62), m["body"], 0.07)
        sphere("Robot hand", (x * 1.18, -0.02, 0.86), (0.16, 0.16, 0.16), m["accent"])
    for x in (-0.28, 0.28):
        cube("Robot leg", (x, 0, 0.52), (0.22, 0.28, 0.72), m["body"], 0.07)
        cube("Robot foot", (x, -0.13, 0.14), (0.36, 0.52, 0.18), m["dark"], 0.055)


def build_product(m):
    cube("Main product housing", (0, 0, 0.72), (2.25, 1.45, 0.34), m["body"], 0.16)
    cube("Glass display", (0, -0.01, 0.90), (1.92, 1.12, 0.025), m["glass"], 0.035)
    torus("Precision control ring", (0.72, 0.0, 0.93), 0.12, 0.025, m["accent"])
    for x in (-0.82, -0.55, -0.28):
        cube("Control detail", (x, 0.55, 0.91), (0.12, 0.12, 0.045), m["accent"], 0.018)


def build_train(m):
    # Multi-car passenger train with readable glazing, bogies and front lights.
    for index, x in enumerate((-2.15, 0.0, 2.15)):
        cube("Passenger carriage %02d" % (index + 1), (x, 0, 0.92), (2.05, 1.12, 0.92), m["body"], 0.22)
        cube("Carriage roof %02d" % (index + 1), (x, 0, 1.40), (1.78, 1.02, 0.12), m["accent"], 0.06)
        for wx in (-0.72, -0.24, 0.24, 0.72):
            cube("Passenger window", (x + wx, -0.568, 1.12), (0.30, 0.025, 0.30), m["glass"], 0.045)
        for wx in (-0.62, 0.62):
            for y in (-0.48, 0.48):
                cylinder("Train wheel", (x + wx, y, 0.36), 0.25, 0.13, m["dark"], (math.pi / 2, 0, 0))
                cylinder("Wheel hub", (x + wx, y * 1.02, 0.36), 0.12, 0.14, m["light"], (math.pi / 2, 0, 0))
    cube("Locomotive nose", (-3.22, 0, 0.82), (0.28, 0.92, 0.66), m["accent"], 0.12)
    for y in (-0.28, 0.28):
        sphere("Headlight", (-3.37, y, 0.90), (0.06, 0.09, 0.09), m["light"])
    cube("Front windshield", (-3.23, -0.48, 1.24), (0.035, 0.66, 0.32), m["glass"], 0.025)


def build_rocket(m):
    # Upright launch vehicle with nose cone, segmented tank, fins and engine bells.
    cylinder("Rocket main tank", (0, 0, 1.45), 0.48, 2.25, m["body"], vertices=64)
    cone("Rocket nose cone", (0, 0, 2.82), 0.48, 0.025, 0.62, m["accent"])
    cylinder("Interstage ring", (0, 0, 0.32), 0.51, 0.16, m["accent"])
    for z in (0.68, 1.35, 2.02):
        torus("Tank seam", (0, 0, z), 0.482, 0.018, m["light"])
    for angle in (0, math.pi / 2, math.pi, 3 * math.pi / 2):
        fin = cube("Rocket stabilizer fin", (math.cos(angle) * 0.48, math.sin(angle) * 0.48, 0.28), (0.52, 0.10, 0.58), m["accent"], 0.035)
        fin.rotation_euler[2] = angle
    for x in (-0.20, 0.0, 0.20):
        cylinder("Rocket engine bell", (x, 0, 0.02), 0.105, 0.38, m["dark"], vertices=32)


def build_wind_turbine(m):
    # Utility-scale wind turbine with tapered tower, nacelle and three blades.
    cone("Tapered turbine tower", (0, 0, 1.55), 0.18, 0.085, 3.1, m["light"])
    cylinder("Rotor hub", (0, -0.02, 3.18), 0.20, 0.32, m["accent"], (math.pi / 2, 0, 0))
    cube("Nacelle housing", (0, -0.25, 3.18), (0.72, 0.38, 0.34), m["body"], 0.12)
    for angle in (0, 2 * math.pi / 3, 4 * math.pi / 3):
        blade_location = (math.sin(angle) * 0.74, -0.48, 3.18 + math.cos(angle) * 0.74)
        blade = cube("Rotor blade", blade_location, (0.12, 0.10, 1.48), m["light"], 0.055)
        blade.rotation_euler[1] = angle
    cylinder("Tower base flange", (0, 0, 0.12), 0.27, 0.12, m["accent"])



BUILDERS = {
    "aircraft": build_aircraft,
    "building": build_building,
    "car": build_car,
    "ship": build_ship,
    "tree": build_tree,
    "drone": build_drone,
    "furniture": build_furniture,
    "robot": build_robot,
    "train": build_train,
    "rocket": build_rocket,
    "wind_turbine": build_wind_turbine,
    "product": build_product,
}


def build_model(prompt, style):
    kind = detect_type(prompt)
    materials = palette(style)
    BUILDERS[kind](materials)
    return kind, materials
