import math
import matplotlib.pyplot as plt
from matplotlib.collections import PatchCollection
import glob
import os
import time
import numpy as np
import imageio.v2 as imageio
import json

# Data: 03/11/24
# Updated: 31/07/25

init = time.time()

def distance(p1, p2):
    return np.sqrt((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2)

def generate_points_wout_superposition(num_points, limit_x, limit_y, radiu_min, radiu_max, max_attempt=1000000):
    pontos = []
    attempts = 0

    while len(pontos) < num_points and attempts < max_attempt:
        new_x = np.random.uniform(radiu_max, limit_x - radiu_max)
        new_y = np.random.uniform(radiu_max, limit_y - radiu_max)
        new_radiu = np.random.uniform(radiu_min, radiu_max)

        # arredonda antes de testar, para testar exatamente o ponto que sera salvo
        new_x, new_y, new_radiu = round(new_x, 6), round(new_y, 6), round(new_radiu, 6)
        new_point = (new_x, new_y, new_radiu)

        sobrepoe = False

        for px, py, pr in pontos:
            center_distance = distance((new_x, new_y), (px, py))
            sum_radius = new_radiu + pr
            if center_distance < sum_radius:
                sobrepoe = True
                break

        if not sobrepoe:
            pontos.append(new_point)

        attempts += 1

    if len(pontos) < num_points:
        print(f"Aviso: so foi possivel gerar {len(pontos)} de {num_points} particulas em {max_attempt} tentativas")

    return pontos

def moviment_particle(xo, yo, vpx, vpy, deltat):
    xp = xo + vpx * deltat
    yp = yo + vpy * deltat
    return (xp, yp)

def mj(pr, radiu_max, me):
    m2 = 2e12*(1+((pr-1)/radiu_max))*me
    return m2

def elastic_collision(v1x, v1y, v2x, v2y, x1, y1, x2, y2, m1, m2):
    """Colisao elastica 2D entre dois discos (conserva momento linear e energia).

    Recebe as velocidades ANTES da colisao e devolve as duas velocidades DEPOIS.
    A formula so depende da direcao entre os centros, entao funciona direto nas
    coordenadas arbitrarias (o fator de escala se cancela).
    """
    nx, ny = x1 - x2, y1 - y2
    d2 = nx**2 + ny**2
    proj = ((v1x - v2x)*nx + (v1y - v2y)*ny) / d2
    k1 = 2*m2/(m1 + m2) * proj
    k2 = 2*m1/(m1 + m2) * proj
    v1x_new, v1y_new = v1x - k1*nx, v1y - k1*ny
    v2x_new, v2y_new = v2x + k2*nx, v2y + k2*ny
    return v1x_new, v1y_new, v2x_new, v2y_new

def collision(pontos, xp, yp, vpx, vpy, rp, radiu_min):
    """Procura o grao mais proximo em contato com o eletron que ele esteja se APROXIMANDO.

    Se o eletron ja esta se afastando do grao (resultado de uma colisao anterior),
    nao conta de novo; isso evita a mesma colisao ser processada em varios frames.
    Retorna o indice do grao ou None.
    """
    best_id, best_dist = None, None
    for idx, (px, py, pr) in enumerate(pontos):
        dx = xp - px
        dy = yp - py
        center_distance = math.sqrt(dx**2 + dy**2)
        sum_radius = rp + pr

        if center_distance < sum_radius + radiu_min*0.3:
            aproximando = (vpx*dx + vpy*dy) < 0
            if aproximando and (best_dist is None or center_distance < best_dist):
                best_id, best_dist = idx, center_distance

    return best_id

def campo_descarga(vpy, vpy_drift, deltat, tau_relax):
    """Puxa o eletron para baixo (descarga eletrica).

    A velocidade vertical relaxa para a velocidade de deriva vpy_drift com tempo
    caracteristico tau_relax. Em queda livre (vpy == vpy_drift) nada muda; depois
    de uma colisao o eletron volta a acelerar para baixo.
    """
    if tau_relax <= 0:
        return vpy
    fator = min(deltat / tau_relax, 1.0)
    return vpy + (vpy_drift - vpy) * fator


# inicia as variaveis armazenadas no json
with open("parameters.json", "r") as f:
    config = json.load(f)

# atrubuicao variaveis com uso do json
num_points = config["num_points"]
max_attempts = config["max_attempts"]
limit_x = config["limit_x"]
limit_y = config["limit_y"]
radiu_min = config["radiu_min"]
radiu_max = config["radiu_max"]
xo = config["xo"]
yo = config["yo"]
vpx = config["vpx"]
vpy = config["vpy"]
vp2x = config["vp2x"] # velocidade dos graos antes de cada colisao (graos em repouso: 0)
vp2y = config["vp2y"]
rp = config["rp"]
me = config["me"]
deltat = config["deltat"]
deltat2 = config["deltat2"]
frame_count = config["frame_count"]
num_falling_particles = config["num_falling_particles"] # numero de eletrons
spacing = config["spacing"] # espacamento entre os eletrons, ajusatar dps pra tds ficarem centralizados
tau_relax = config.get("tau_relax", 1e-4) # tempo para o eletron voltar a velocidade de queda apos colisao
max_frames = config.get("max_frames", 5000) # trava de seguranca contra loop infinito
seed = config.get("seed", None) # null = aleatorio; um numero = sempre o mesmo resultado

if seed is not None:
    np.random.seed(seed)

falling_particles = []
# formato de "gota"
rows = [1, 2, 4, 4, 2]  # n particulas permitidas em cada linha
row_dy = 2 # espaçamento vertical entre linhas
row_dx = 1 # espaçamento horizontal entre partículas
x_start = xo # poss base de x
y_start = yo # pos base y

if sum(rows) != num_falling_particles:
    print(f"Aviso: num_falling_particles={num_falling_particles} no json, mas a formacao tem {sum(rows)} eletrons")

for row_index, num_in_row in enumerate(rows):
    y_pos = y_start + row_index * row_dy

    # centralizar partic. em torno de x_start
    x_first = x_start - (num_in_row - 1) * row_dx / 2

    for j in range(num_in_row):
        x_pos = x_first + j * row_dx
        falling_particles.append({
            'xp': x_pos,
            'yp': y_pos,
            'vpx': vpx,
            'vpy': vpy,
            'rp': rp,
            'trajectory': [(x_pos, y_pos)],
            'collided': False,
            'active': True
        })


# gera particulas do tipo2
points = generate_points_wout_superposition(num_points, limit_x, limit_y, radiu_min, radiu_max, max_attempts)

# salva coordenadas e raios
with open("coord.txt", "w") as arquivo:
    for x, y, raio in points:
        arquivo.write(f"{x:.4f} {y:.4f} {raio:.4f}\n")

with open("radius.txt", "w") as arquivo:
    for x, y, raio in points:
        arquivo.write(f"{raio:.1f}\n")

print(f"Total Particles: {len(points)}")
print(f"Total Falling Particles: {len(falling_particles)}")
# Inicialização do tracker de colisões em particulas do tipo 2
collision_tracker = {i: [] for i in range(len(points))} # dicionário onde a chave é o índice da partícula fixa, e o valor é uma lista de deslocamentos causados por elétrons

# [Diretório para frames] - apaga frames antigos para o GIF nao misturar execucoes
frames_dir = "frames"
os.makedirs(frames_dir, exist_ok=True)
for old_frame in glob.glob(os.path.join(frames_dir, "frame_*.png")):
    os.remove(old_frame)
first_frame = frame_count

# limite de cima do grafico: mostra a gota inteira mesmo se ela comecar acima de limit_y
top_y = max(limit_y, max(p['yp'] for p in falling_particles) + rp + 1)

colors = ['red', 'blue', 'green', 'purple', 'orange']
fig, ax = plt.subplots(figsize=(6, 6 * top_y / limit_x))

total_collisions = 0

while any(p['active'] for p in falling_particles) and frame_count - first_frame < max_frames:

    # movimenta todos os eletrons
    for particle in falling_particles:
        if particle['active']:
            particle['vpy'] = campo_descarga(particle['vpy'], vpy, deltat, tau_relax)
            particle['xp'], particle['yp'] = moviment_particle(particle['xp'], particle['yp'], particle['vpx'], particle['vpy'], deltat)
            particle['trajectory'].append((particle['xp'], particle['yp']))

    # verifica e processa colisoes
    for particle in falling_particles:
        if not particle['active']:
            continue
        part_id = collision(points, particle['xp'], particle['yp'], particle['vpx'], particle['vpy'], particle['rp'], radiu_min)
        if part_id is None:
            continue

        x2, y2, r2 = points[part_id]
        particle['collided'] = True
        total_collisions += 1

        # calculo massa real
        m2 = mj(r2, radiu_max, me)

        # colisao elastica: atualiza eletron e grao ao mesmo tempo, com as velocidades de ANTES
        particle['vpx'], particle['vpy'], v2x_new, v2y_new = elastic_collision(
            particle['vpx'], particle['vpy'], vp2x, vp2y,
            particle['xp'], particle['yp'], x2, y2, me, m2)

        # o eletron nunca sobe: a componente vertical para cima e absorvida pelo campo da descarga
        if particle['vpy'] > 0:
            particle['vpy'] = 0.0

        # tira o eletron de dentro do grao (o passo de tempo discreto deixa ele entrar um pouco)
        nx, ny = particle['xp'] - x2, particle['yp'] - y2
        dist = math.sqrt(nx**2 + ny**2)
        contato = particle['rp'] + r2 + radiu_min*0.3
        if 0 < dist < contato:
            particle['xp'] = x2 + nx / dist * contato
            particle['yp'] = y2 + ny / dist * contato
            particle['trajectory'][-1] = (particle['xp'], particle['yp'])

        #  acumula deslocamento da partícula tipo 2 (colisão múltipla no frame)
        xf2, yf2 = moviment_particle(x2, y2, v2x_new, v2y_new, deltat2)
        collision_tracker[part_id].append((xf2 - x2, yf2 - y2))

    # eletrons que chegaram ao fundo ou sairam pelas laterais param
    for particle in falling_particles:
        if particle['active'] and (particle['yp'] <= 0 or not (0 <= particle['xp'] <= limit_x)):
            particle['active'] = False

    #  aplica deslocamentos acumulados por partícula após processar todas as colisões do frame
    for part_id, displacements in collision_tracker.items():
        if displacements:  # só se houve colisões para essa partícula
            x0, y0, r2 = points[part_id]
            dx_total = sum(d[0] for d in displacements)
            dy_total = sum(d[1] for d in displacements)
            points[part_id] = (x0 + dx_total, y0 + dy_total, r2)
            collision_tracker[part_id] = []  # limpa para o próximo frame

    # geracao de frames (uma figura reaproveitada; circulos agrupados em colecoes = bem mais rapido)
    ax.clear()
    ax.set_xlim(0, limit_x)
    ax.set_ylim(0, top_y)
    ax.set_aspect('equal')

    # graos de areia
    ax.add_collection(PatchCollection(
        [plt.Circle((x, y), raio) for x, y, raio in points],
        facecolor="green", edgecolor="none", alpha=0.6))

    # trajetoria dos eletrons (preto) e posicao atual (colorida)
    trail, heads, head_colors = [], [], []
    for i, particle in enumerate(falling_particles):
        for (x, y) in particle['trajectory'][:-1]:
            trail.append(plt.Circle((x, y), particle['rp']))
        x, y = particle['trajectory'][-1]
        heads.append(plt.Circle((x, y), particle['rp']))
        head_colors.append(colors[i % len(colors)])
    ax.add_collection(PatchCollection(trail, facecolor="black", edgecolor="none", alpha=0.9))
    ax.add_collection(PatchCollection(heads, facecolor=head_colors, edgecolor="none", alpha=0.9))

    ax.set_title(f"Frame {frame_count}")
    ax.grid(True)
    fig.savefig(f"{frames_dir}/frame_{frame_count:04d}.png", dpi=100)
    frame_count += 1

plt.close(fig)

if any(p['active'] for p in falling_particles):
    print(f"Aviso: simulacao parada no limite de {max_frames} frames com eletrons ainda ativos")
print(f"Total Collisions: {total_collisions}")

for i, particle in enumerate(falling_particles):
    with open(f"trajectory_particle_fall_{i}.txt", "w") as f:
        for x, y in particle['trajectory']:
            f.write(f"{x:.4f} {y:.4f}\n")

with imageio.get_writer(f"multiple_particle_fall_{len(points)}.gif", mode='I', duration=0.1) as writer:
    for i in range(first_frame, frame_count):
        frame_path = f"{frames_dir}/frame_{i:04d}.png"
        if os.path.exists(frame_path):
            image = imageio.imread(frame_path)
            writer.append_data(image)

print(f"GIF saved as: multiple_particle_fall_{len(points)}.gif")

# verifica e salva particulas tipo 2 coladas (sobrepostas)
overlapped = []
for i in range(len(points)):
    for j in range(i + 1, len(points)):
        x1, y1, r1 = points[i]
        x2, y2, r2 = points[j]
        dist = math.sqrt((x1 - x2)**2 + (y1 - y2)**2)
        if dist < (r1 + r2):  # tem sobreposição
            overlapped.append((x1, y1, r1))
            overlapped.append((x2, y2, r2))

# remove duplicatas mantendo a ordem
unique_overlapped = list(dict.fromkeys(overlapped))

with open("overlapped_particles.txt", "w") as f:
    for x, y, r in unique_overlapped:
        f.write(f"{x:.4f} {y:.4f} {r:.4f}\n")

print(f"Overlapped Particles Saved: {len(unique_overlapped)}")

end = time.time()
print(f"Time: {end - init:.4f} sec.")
