// Soap bubbles over a transparent layer. Output is premultiplied alpha, so the
// real desktop wallpaper shows through wherever a bubble is clear.

#define MAX_BUBBLES 16

struct Bubble {
    float2 center;   // pixels
    float radius;    // pixels
    float opacity;   // life-cycle fade times depth
    float seed;
    float time;      // seconds lived
    float softness;  // edge width in pixels
    float pad;
};

cbuffer Frame : register(b0) {
    float2 screen;
    float has_wallpaper;
    float iridescence;
    Bubble bubbles[MAX_BUBBLES];
};

Texture2D wallpaper : register(t0);
SamplerState linear_clamp : register(s0);

struct V2P {
    float4 pos : SV_Position;
    float2 pixel : TEXCOORD0;
    nointerpolation uint id : TEXCOORD1;
};

V2P vs_main(uint vertex : SV_VertexID) {
    static const float2 corners[6] = {
        float2(-1, -1), float2(1, -1), float2(-1, 1),
        float2(-1, 1), float2(1, -1), float2(1, 1)
    };
    V2P o;
    o.id = vertex / 6;
    Bubble b = bubbles[o.id];
    o.pixel = b.center + corners[vertex % 6] * (b.radius * 1.04 + 2);
    o.pos = float4(o.pixel / screen * float2(2, -2) + float2(-1, 1), 0, 1);
    return o;
}

float luminance(float3 c) { return dot(c, float3(0.2126, 0.7152, 0.0722)); }

float3 backdrop(float2 pixel, float lod) {
    float3 c = wallpaper.SampleLevel(linear_clamp, pixel / screen, lod).rgb;
    return lerp(float3(0.5, 0.5, 0.5), c, has_wallpaper);
}

// Slow swirl of the soap film; smooth and never visibly repeating.
float film_flow(float2 p, float t, float seed) {
    float2 q = p * 2.1 + seed;
    q += 0.55 * float2(sin(q.y * 1.3 + t * 0.11), cos(q.x * 1.1 - t * 0.09));
    q += 0.35 * float2(sin(q.y * 2.3 - t * 0.07), cos(q.x * 2.0 + t * 0.13));
    return sin(q.x + 0.6 * q.y) * 0.6 + sin(q.y * 1.7 - q.x * 0.4) * 0.4;
}

// Light reflected by a thin film of the given thickness (nanometres).
float3 thin_film(float thickness, float cos_view) {
    const float n = 1.33;
    float cos_film = sqrt(1 - (1 - cos_view * cos_view) / (n * n));
    float3 phase = 6.28318 * 2 * n * thickness * cos_film / float3(640, 540, 455);
    return 0.5 - 0.5 * cos(phase);
}

// A soft light source reflected at direction `at`, stretched along the rim.
float glint(float2 p, float2 at, float along, float across) {
    float2 radial = normalize(at);
    float2 d = p - at;
    float2 local = float2(dot(d, float2(-radial.y, radial.x)), dot(d, radial));
    local.y += local.x * local.x * 0.6;  // follow the curvature
    local /= float2(along, across);
    return exp(-dot(local, local));
}

float4 ps_main(V2P i) : SV_Target {
    Bubble b = bubbles[i.id];
    float2 p = (i.pixel - b.center) / b.radius;
    float t = b.time;

    float angle = atan2(p.y, p.x);
    float wobble = 0.008 * sin(2 * angle + t * 0.53 + b.seed)
                 + 0.005 * sin(3 * angle - t * 0.41 + b.seed * 1.7);
    p /= 1 + wobble;
    float r = length(p);
    float coverage = 1 - smoothstep(1 - b.softness / b.radius, 1, r);
    if (coverage <= 0) discard;

    float z = sqrt(saturate(1 - r * r));
    float grazing = 1 - z;
    float rim = grazing * grazing * grazing;

    // The film barely bends light in the middle and more towards the rim.
    float bend = r * r * r * r * 0.10 * b.radius;
    float3 behind = backdrop(i.pixel - p * bend, 0.5);
    float3 ambient = backdrop(i.pixel + p * b.radius * 1.5, 6);
    float bright = luminance(backdrop(i.pixel, 5));

    // Reflections take on the colours of the surrounding wallpaper.
    float3 light = lerp(ambient, float3(1, 1, 1), 0.65);
    float thickness = 330 + 170 * p.y + 95 * film_flow(p, t, b.seed);
    float3 film = thin_film(thickness, z);
    film = lerp(luminance(film).xxx, film, iridescence);
    float3 reflected = light * film * (0.07 + 0.75 * rim + 0.28 * grazing);
    reflected += light * 0.30 * smoothstep(0.88, 0.98, r);

    float2 sway = 0.015 * float2(sin(t * 0.31 + b.seed), cos(t * 0.27 + b.seed));
    float shine = 0.85 * glint(p, float2(-0.46, -0.56) + sway, 0.20, 0.075)
                + 0.32 * glint(p, float2(0.42, 0.52) - sway, 0.16, 0.055);
    reflected += lerp(light, float3(1, 1, 1), 0.6) * shine;

    // On bright wallpapers added light is invisible, so the rim shades slightly.
    float shade = lerp(0.08, 0.32, smoothstep(0.35, 0.95, bright)) * (rim + 0.06);
    // The refracted copy has no icons in it, so it stays a narrow band at the
    // rim; elsewhere the real desktop, icons included, shows through.
    float refract_amount = has_wallpaper * smoothstep(0.78, 0.98, r) * 0.7;

    // Layer: refracted backdrop, then shading, then reflections (screen-like).
    float3 color = behind * refract_amount * (1 - shade);
    float alpha = 1 - (1 - refract_amount) * (1 - shade);
    reflected = saturate(reflected);
    float cover = max(reflected.r, max(reflected.g, reflected.b)) * 0.8;
    color = color * (1 - cover) + reflected;
    alpha = alpha + cover * (1 - alpha);

    // Dither to keep the faint gradients free of banding.
    float noise = frac(52.9829189 * frac(dot(i.pos.xy, float2(0.06711056, 0.00583715)))) - 0.5;
    float fade = coverage * b.opacity;
    return saturate(float4(color, alpha) * fade + float4(noise.xxx / 255, 0) * fade);
}
