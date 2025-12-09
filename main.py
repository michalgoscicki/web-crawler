import tkinter as tk
from tkinter import ttk, scrolledtext
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import time
import csv
import networkx as nx
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from collections import deque
import threading
from concurrent.futures import ThreadPoolExecutor
import math


# --- LOGIKA CRAWLERA ---

class WebCrawler:
    def __init__(self, start_url, max_depth, max_time, threads, log_callback):
        self.start_url = start_url
        self.max_depth = max_depth
        self.max_time = max_time
        self.num_threads = threads
        self.log = log_callback

        self.visited = set()
        self.lock = threading.Lock()
        self.graph = nx.DiGraph()
        self.scraped_data = []
        self.start_time = 0
        self.running = False

    def is_valid_url(self, url):
        parsed = urlparse(url)
        return bool(parsed.netloc) and bool(parsed.scheme)

    def get_page_data(self, url):
        try:
            response = requests.get(url, timeout=5)
            if "text/html" not in response.headers.get("Content-Type", ""):
                return [], "", ""

            soup = BeautifulSoup(response.text, 'html.parser')

            # Tytuł
            if soup.title and soup.title.string:
                page_title = soup.title.string.strip()
            else:
                page_title = "Brak tytułu"

            text_content = soup.get_text(separator=' ', strip=True)

            links = []
            for a_tag in soup.find_all("a", href=True):
                href = a_tag.attrs.get("href")
                if not href: continue
                absolute_link = urljoin(url, href).split('#')[0]
                if self.is_valid_url(absolute_link):
                    links.append(absolute_link)

            return links, text_content, page_title

        except Exception as e:
            return [], "", ""

    def save_to_csv(self, filename="wyniki_crawler.csv"):
        if not self.scraped_data:
            self.log("[INFO] Brak danych do zapisu.")
            return
        try:
            with open(filename, mode='w', newline='', encoding='utf-8') as file:
                writer = csv.writer(file)
                writer.writerow(["URL", "Title", "Text Snippet"])
                for row in self.scraped_data:
                    writer.writerow(row)
            self.log(f"[SUKCES] Zapisano do: {filename}")
        except Exception as e:
            self.log(f"[BŁĄD] CSV Error: {e}")

    def add_node_to_graph(self, url, title):
        self.graph.add_node(url, title=title)

    def crawl(self, method="BFS"):
        self.start_time = time.time()
        self.running = True

        links, content, title = self.get_page_data(self.start_url)
        self.visited.add(self.start_url)
        self.add_node_to_graph(self.start_url, title)
        self.scraped_data.append((self.start_url, title, content[:500]))

        queue = deque([(self.start_url, 0)])
        self.log(f"--- START: {method} ---")

        if self.num_threads > 1:
            self._crawl_multithreaded(queue)
        else:
            self._crawl_sequential(queue, method)

        self.log(f"--- KONIEC. Odwiedzono: {len(self.visited)} ---")
        self.running = False

    def _crawl_sequential(self, container, method):
        while container and self.running:
            if time.time() - self.start_time > self.max_time: break
            if method == "BFS":
                current_url, depth = container.popleft()
            else:
                current_url, depth = container.pop()

            if depth >= self.max_depth: continue

            self.log(f"[{method}] {current_url}")
            links, content, title = self.get_page_data(current_url)
            self.add_node_to_graph(current_url, title)
            self.scraped_data.append((current_url, title, content[:500]))

            for link in links:
                if link not in self.visited:
                    self.visited.add(link)
                    self.graph.add_edge(current_url, link)
                    container.append((link, depth + 1))

    def _crawl_multithreaded(self, queue):
        with ThreadPoolExecutor(max_workers=self.num_threads) as executor:
            while queue and self.running:
                if time.time() - self.start_time > self.max_time: break
                futures = []
                while queue:
                    futures.append(queue.popleft())
                    if len(futures) >= self.num_threads * 2: break
                if not futures: break

                def process(data):
                    url, depth = data
                    if depth >= self.max_depth: return []
                    links, content, title = self.get_page_data(url)
                    with self.lock:
                        self.add_node_to_graph(url, title)
                        self.scraped_data.append((url, title, content[:500]))
                    tasks = []
                    for link in links:
                        with self.lock:
                            if link not in self.visited:
                                self.visited.add(link)
                                self.graph.add_edge(url, link)
                                tasks.append((link, depth + 1))
                    return tasks

                for res in executor.map(process, futures):
                    for item in res: queue.append(item)


# --- GUI i WIZUALIZACJA ---

class CrawlerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Advanced Web Crawler")
        self.root.geometry("700x650")

        # Konfiguracja
        config_frame = ttk.LabelFrame(root, text="Konfiguracja")
        config_frame.pack(padx=10, pady=5, fill="x")

        ttk.Label(config_frame, text="Start URL:").grid(row=0, column=0, sticky="w", padx=5)
        self.url_entry = ttk.Entry(config_frame, width=50)
        self.url_entry.insert(0, "https://www.python.org")
        self.url_entry.grid(row=0, column=1, columnspan=3, padx=5, pady=5)

        ttk.Label(config_frame, text="Głębokość:").grid(row=1, column=0, sticky="w", padx=5)
        self.depth_spin = ttk.Spinbox(config_frame, from_=1, to=10, width=5)
        self.depth_spin.set(2)
        self.depth_spin.grid(row=1, column=1, sticky="w", padx=5)

        ttk.Label(config_frame, text="Czas (s):").grid(row=1, column=2, sticky="w", padx=5)
        self.time_spin = ttk.Spinbox(config_frame, from_=5, to=300, width=5)
        self.time_spin.set(10)
        self.time_spin.grid(row=1, column=3, sticky="w", padx=5)

        ttk.Label(config_frame, text="Wątki:").grid(row=2, column=0, sticky="w", padx=5)
        self.threads_spin = ttk.Spinbox(config_frame, from_=1, to=10, width=5)
        self.threads_spin.set(1)
        self.threads_spin.grid(row=2, column=1, sticky="w", padx=5)

        self.method_var = tk.StringVar(value="BFS")
        ttk.Radiobutton(config_frame, text="BFS", variable=self.method_var, value="BFS").grid(row=2, column=2)
        ttk.Radiobutton(config_frame, text="DFS", variable=self.method_var, value="DFS").grid(row=2, column=3)

        self.csv_var = tk.BooleanVar(value=True)
        self.viz_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(config_frame, text="Zapisz CSV", variable=self.csv_var).grid(row=3, column=0, columnspan=2,
                                                                                     sticky="w", padx=5)
        ttk.Checkbutton(config_frame, text="Pokaż Graf", variable=self.viz_var).grid(row=3, column=2, columnspan=2,
                                                                                     sticky="w", padx=5)

        self.start_btn = ttk.Button(root, text="START", command=self.start_thread)
        self.start_btn.pack(pady=5)

        self.log_area = scrolledtext.ScrolledText(root, state='disabled', height=10)
        self.log_area.pack(fill="both", expand=True, padx=10, pady=5)

    def log_message(self, message):
        self.log_area.config(state='normal')
        self.log_area.insert(tk.END, message + "\n")
        self.log_area.see(tk.END)
        self.log_area.config(state='disabled')

    def start_thread(self):
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        self.start_btn.config(state='disabled')
        try:
            crawler = WebCrawler(
                self.url_entry.get(),
                int(self.depth_spin.get()),
                int(self.time_spin.get()),
                int(self.threads_spin.get()),
                self.log_message
            )
            method = "BFS" if int(self.threads_spin.get()) > 1 else self.method_var.get()
            crawler.crawl(method)

            if self.csv_var.get():
                crawler.save_to_csv()
            if self.viz_var.get():
                self.root.after(0, lambda: self.show_graph_window(crawler.graph))

        except Exception as e:
            self.log_message(f"Error: {e}")
        finally:
            self.start_btn.config(state='normal')

    def show_graph_window(self, graph):
        """Tworzy nowe okno z wykresem, paskiem narzędzi i obsługą scrolla."""
        if graph.number_of_nodes() == 0:
            self.log_message("Brak danych do wizualizacji.")
            return

        window = tk.Toplevel(self.root)
        window.title("Mapa Sieci (Scroll to Zoom)")
        window.geometry("900x700")

        # Tworzenie figury Matplotlib
        fig, ax = plt.subplots(figsize=(8, 6))
        layout = nx.spring_layout(graph, seed=42, k=0.6)

        nx.draw_networkx_nodes(graph, layout, ax=ax, node_size=80, node_color='skyblue')
        nx.draw_networkx_edges(graph, layout, ax=ax, alpha=0.3, arrows=True)
        ax.set_title("Kółko myszy: Zoom | Lewy przycisk: Pokaż info | Prawy przycisk: Przesuń", fontsize=10)
        ax.axis('off')

        # Dymek informacyjny
        annot = ax.annotate("", xy=(0, 0), xytext=(10, 10), textcoords="offset points",
                            bbox=dict(boxstyle="round", fc="w"), arrowprops=dict(arrowstyle="->"))
        annot.set_visible(False)

        # Osadzanie w Tkinter
        canvas = FigureCanvasTkAgg(fig, master=window)
        canvas.draw()
        canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=1)

        # PASEK NARZĘDZI (Daje opcje Zoom Box, Pan, Save)
        toolbar = NavigationToolbar2Tk(canvas, window)
        toolbar.update()
        canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=1)

        # --- OBSŁUGA ZDARZEŃ ---

        def update_annot(node_name, pos):
            annot.xy = pos
            title = graph.nodes[node_name].get('title', 'Brak tytułu')
            text = f"{title}\n{node_name}"
            annot.set_text(text)
            annot.get_bbox_patch().set_alpha(0.9)

        def on_click(event):
            # Kliknięcie lewym przyciskiem myszy - Info
            if event.button == 1 and event.inaxes == ax:
                clicked_node = None
                min_dist = float('inf')
                for node, (x, y) in layout.items():
                    dist = math.sqrt((event.xdata - x) ** 2 + (event.ydata - y) ** 2)
                    if dist < 0.05 and dist < min_dist:
                        min_dist = dist
                        clicked_node = node

                if clicked_node:
                    update_annot(clicked_node, layout[clicked_node])
                    annot.set_visible(True)
                else:
                    if annot.get_visible(): annot.set_visible(False)
                canvas.draw_idle()

        def on_scroll(event):
            # Obsługa zoomu kółkiem myszy
            base_scale = 1.1
            # Ustalanie kierunku zoomu
            if event.button == 'up':
                scale_factor = 1 / base_scale
            elif event.button == 'down':
                scale_factor = base_scale
            else:
                return

            # Pobranie obecnych granic osi
            cur_xlim = ax.get_xlim()
            cur_ylim = ax.get_ylim()

            xdata = event.xdata  # Gdzie jest kursor (X)
            ydata = event.ydata  # Gdzie jest kursor (Y)

            if xdata is None or ydata is None:
                # Jeśli kursor poza wykresem, zoomujemy środek
                xdata = (cur_xlim[0] + cur_xlim[1]) / 2
                ydata = (cur_ylim[0] + cur_ylim[1]) / 2

            # Obliczenie nowych granic (zoom centered on mouse cursor)
            new_width = (cur_xlim[1] - cur_xlim[0]) * scale_factor
            new_height = (cur_ylim[1] - cur_ylim[0]) * scale_factor

            relx = (cur_xlim[1] - xdata) / (cur_xlim[1] - cur_xlim[0])
            rely = (cur_ylim[1] - ydata) / (cur_ylim[1] - cur_ylim[0])

            ax.set_xlim([xdata - new_width * (1 - relx), xdata + new_width * relx])
            ax.set_ylim([ydata - new_height * (1 - rely), ydata + new_height * rely])

            canvas.draw_idle()

        # Podpinanie zdarzeń
        canvas.mpl_connect("button_press_event", on_click)
        canvas.mpl_connect("scroll_event", on_scroll)


if __name__ == "__main__":
    root = tk.Tk()
    app = CrawlerApp(root)
    root.mainloop()