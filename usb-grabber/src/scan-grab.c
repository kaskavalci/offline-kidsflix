#define _GNU_SOURCE
/*
 * Read a Linux evdev keyboard node, EVIOCGRAB exclusive, decode KEY_* to ASCII,
 * emit one line per scan (Enter or idle timeout). Never exits on USB reconnect:
 * reopen the device so the stdout pipe stays alive and Kodi never sees a long
 * ungrabbed window while this process is the parent reader.
 *
 * Optional: --listen UNIX_SOCKET forwards the same line protocol to Unix stream
 * socket clients (supervisor pattern: keep this process in a separate unit from
 * Node so restarts do not release the grab). With NOTIFY_SOCKET set, sends
 * READY=1 to systemd after the first successful EVIOCGRAB (for Type=notify).
 */
#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

static int device_fd = -1;
static int client_fd = -1;
static const char *g_socket_path;

static void close_release(void) {
  if (device_fd >= 0) {
    ioctl(device_fd, EVIOCGRAB, 0);
    close(device_fd);
    device_fd = -1;
  }
}

static void cleanup_listen_socket(void) {
  if (g_socket_path) {
    unlink(g_socket_path);
  }
}

static void release_grab_on_signal(int signum) {
  close_release();
  cleanup_listen_socket();
  _exit(signum == 0 ? 0 : 128 + signum);
}

static char key_to_char(unsigned short code, int shift) {
  switch (code) {
    case KEY_1: return shift ? '!' : '1';
    case KEY_2: return shift ? '@' : '2';
    case KEY_3: return shift ? '#' : '3';
    case KEY_4: return shift ? '$' : '4';
    case KEY_5: return shift ? '%' : '5';
    case KEY_6: return shift ? '^' : '6';
    case KEY_7: return shift ? '&' : '7';
    case KEY_8: return shift ? '*' : '8';
    case KEY_9: return shift ? '(' : '9';
    case KEY_0: return shift ? ')' : '0';
    case KEY_MINUS: return shift ? '_' : '-';
    case KEY_EQUAL: return shift ? '+' : '=';
    case KEY_Q: return shift ? 'Q' : 'q';
    case KEY_W: return shift ? 'W' : 'w';
    case KEY_E: return shift ? 'E' : 'e';
    case KEY_R: return shift ? 'R' : 'r';
    case KEY_T: return shift ? 'T' : 't';
    case KEY_Y: return shift ? 'Y' : 'y';
    case KEY_U: return shift ? 'U' : 'u';
    case KEY_I: return shift ? 'I' : 'i';
    case KEY_O: return shift ? 'O' : 'o';
    case KEY_P: return shift ? 'P' : 'p';
    case KEY_LEFTBRACE: return shift ? '{' : '[';
    case KEY_RIGHTBRACE: return shift ? '}' : ']';
    case KEY_A: return shift ? 'A' : 'a';
    case KEY_S: return shift ? 'S' : 's';
    case KEY_D: return shift ? 'D' : 'd';
    case KEY_F: return shift ? 'F' : 'f';
    case KEY_G: return shift ? 'G' : 'g';
    case KEY_H: return shift ? 'H' : 'h';
    case KEY_J: return shift ? 'J' : 'j';
    case KEY_K: return shift ? 'K' : 'k';
    case KEY_L: return shift ? 'L' : 'l';
    case KEY_SEMICOLON: return shift ? ':' : ';';
    case KEY_APOSTROPHE: return shift ? '"' : '\'';
    case KEY_GRAVE: return shift ? '~' : '`';
    case KEY_BACKSLASH: return shift ? '|' : '\\';
    case KEY_Z: return shift ? 'Z' : 'z';
    case KEY_X: return shift ? 'X' : 'x';
    case KEY_C: return shift ? 'C' : 'c';
    case KEY_V: return shift ? 'V' : 'v';
    case KEY_B: return shift ? 'B' : 'b';
    case KEY_N: return shift ? 'N' : 'n';
    case KEY_M: return shift ? 'M' : 'm';
    case KEY_COMMA: return shift ? '<' : ',';
    case KEY_DOT: return shift ? '>' : '.';
    case KEY_SLASH: return shift ? '?' : '/';
    case KEY_SPACE: return ' ';
    default: return 0;
  }
}

static void output_line(const char *line, int listen_mode) {
  if (!listen_mode) {
    fprintf(stdout, "%s\n", line);
    fflush(stdout);
    return;
  }
  if (client_fd < 0) {
    fprintf(stderr, "scan-grab: discarding completed scan (no socket client)\n");
    return;
  }
  size_t len = strlen(line);
  char out[4098];
  if (len + 1 >= sizeof(out)) {
    fprintf(stderr, "scan-grab: line too long, dropping\n");
    return;
  }
  memcpy(out, line, len);
  out[len] = '\n';
  size_t total = len + 1;
  size_t pos = 0;
  while (pos < total) {
    ssize_t w = write(client_fd, out + pos, total - pos);
    if (w < 0) {
      if (errno == EINTR) {
        continue;
      }
      fprintf(stderr, "scan-grab: write to client: %s\n", strerror(errno));
      close(client_fd);
      client_fd = -1;
      return;
    }
    pos += (size_t)w;
  }
}

static void submit(char *buffer, size_t *length, int listen_mode) {
  while (*length > 0 && (buffer[*length - 1] == '\n' || buffer[*length - 1] == '\r' || buffer[*length - 1] == ' ')) {
    *length -= 1;
  }
  if (*length == 0) {
    buffer[0] = '\0';
    return;
  }
  buffer[*length] = '\0';
  output_line(buffer, listen_mode);
  *length = 0;
  buffer[0] = '\0';
}

static int open_and_grab(const char *device_path) {
  int fd = open(device_path, O_RDONLY);
  if (fd < 0) {
    fprintf(stderr, "scanner open %s: %s\n", device_path, strerror(errno));
    return -1;
  }
  if (ioctl(fd, EVIOCGRAB, 1) < 0) {
    fprintf(stderr, "scanner EVIOCGRAB %s: %s\n", device_path, strerror(errno));
    close(fd);
    return -1;
  }
  device_fd = fd;
  return 0;
}

static void sleep_ms(int ms) {
  if (ms < 1) {
    ms = 1;
  }
  usleep((useconds_t)ms * 1000);
}

static void sd_notify_text(const char *state) {
  const char *e = getenv("NOTIFY_SOCKET");
  if (!e || !*e) {
    return;
  }
  int fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC, 0);
  if (fd < 0) {
    return;
  }
  struct sockaddr_un sa;
  memset(&sa, 0, sizeof(sa));
  sa.sun_family = AF_UNIX;
  socklen_t salen;
  if (e[0] == '@') {
    size_t n = strlen(e + 1);
    if (n + 1 >= sizeof(sa.sun_path)) {
      close(fd);
      return;
    }
    sa.sun_path[0] = '\0';
    memcpy(sa.sun_path + 1, e + 1, n);
    salen = (socklen_t)(offsetof(struct sockaddr_un, sun_path) + 1 + n);
  } else {
    if (strlen(e) >= sizeof(sa.sun_path)) {
      close(fd);
      return;
    }
    memcpy(sa.sun_path, e, strlen(e) + 1);
    salen = (socklen_t)(offsetof(struct sockaddr_un, sun_path) + strlen(sa.sun_path) + 1);
  }
  (void)sendto(fd, state, strlen(state), MSG_NOSIGNAL, (struct sockaddr *)&sa, salen);
  close(fd);
}

static int setup_listen_unix(const char *path) {
  size_t plen = strlen(path);
  if (plen == 0 || plen >= sizeof(struct sockaddr_un) - offsetof(struct sockaddr_un, sun_path)) {
    fprintf(stderr, "scan-grab: socket path too long\n");
    return -1;
  }
  int srv = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
  if (srv < 0) {
    fprintf(stderr, "scan-grab: socket: %s\n", strerror(errno));
    return -1;
  }
  struct sockaddr_un addr;
  memset(&addr, 0, sizeof(addr));
  addr.sun_family = AF_UNIX;
  memcpy(addr.sun_path, path, plen + 1);
  unlink(path);
  if (bind(srv, (struct sockaddr *)&addr, (socklen_t)(offsetof(struct sockaddr_un, sun_path) + plen + 1)) < 0) {
    fprintf(stderr, "scan-grab: bind %s: %s\n", path, strerror(errno));
    close(srv);
    return -1;
  }
  if (chmod(path, 0666) != 0) {
    fprintf(stderr, "scan-grab: chmod %s: %s\n", path, strerror(errno));
  }
  if (listen(srv, 4) < 0) {
    fprintf(stderr, "scan-grab: listen: %s\n", strerror(errno));
    close(srv);
    unlink(path);
    return -1;
  }
  return srv;
}

int main(int argc, char **argv) {
  const char *device_path;
  const char *listen_path = NULL;
  int listen_mode = 0;
  int idle_ms = 350;
  int reconnect_ms = 250;
  char buffer[4096];
  size_t length = 0;
  int listen_fd = -1;
  int notified_ready = 0;

  if (argc >= 2 && strcmp(argv[1], "--listen") == 0) {
    if (argc < 4) {
      fprintf(stderr, "Usage: %s --listen UNIX_SOCKET /dev/input/eventX [idle-ms] [reconnect-ms]\n", argv[0]);
      fprintf(stderr, "       %s /dev/input/eventX [idle-ms] [reconnect-ms]\n", argv[0]);
      return 2;
    }
    listen_mode = 1;
    listen_path = argv[2];
    device_path = argv[3];
    g_socket_path = listen_path;
    if (argc >= 5) {
      idle_ms = atoi(argv[4]);
      if (idle_ms < 50) {
        idle_ms = 50;
      }
    }
    if (argc >= 6) {
      reconnect_ms = atoi(argv[5]);
      if (reconnect_ms < 50) {
        reconnect_ms = 50;
      }
    }
  } else {
    if (argc < 2) {
      fprintf(stderr, "Usage: %s /dev/input/eventX [idle-ms] [reconnect-ms]\n", argv[0]);
      fprintf(stderr, "       %s --listen UNIX_SOCKET /dev/input/eventX [idle-ms] [reconnect-ms]\n", argv[0]);
      fprintf(stderr, "  idle-ms: submit partial buffer after this quiet period (default 350)\n");
      fprintf(stderr,
              "  reconnect-ms: base delay after device loss; reopen retries double up to 8s (default 250)\n");
      return 2;
    }
    device_path = argv[1];
    if (argc >= 3) {
      idle_ms = atoi(argv[2]);
      if (idle_ms < 50) {
        idle_ms = 50;
      }
    }
    if (argc >= 4) {
      reconnect_ms = atoi(argv[3]);
      if (reconnect_ms < 50) {
        reconnect_ms = 50;
      }
    }
  }

  signal(SIGINT, release_grab_on_signal);
  signal(SIGTERM, release_grab_on_signal);
  if (listen_mode) {
    signal(SIGPIPE, SIG_IGN);
  }
  if (!listen_mode) {
    setvbuf(stdout, NULL, _IOLBF, 0);
  }

  if (listen_mode) {
    listen_fd = setup_listen_unix(listen_path);
    if (listen_fd < 0) {
      return 1;
    }
    fprintf(stderr, "scan-grab: listening on %s\n", listen_path);
  }

  /* After USB replug, open() may succeed while EVIOCGRAB returns EBUSY (e.g. Kodi
   * grabbed the node first). Fixed short sleeps hammer the journal; exponential
   * backoff caps journal noise and gives the stack time to release the device. */
  const int backoff_max_ms = 8000;
  for (;;) {
    int backoff_ms = reconnect_ms;
    while (open_and_grab(device_path) < 0) {
      fprintf(stderr, "scanner not ready; sleeping %d ms before retry\n", backoff_ms);
      sleep_ms(backoff_ms);
      if (backoff_ms < backoff_max_ms) {
        int next = backoff_ms * 2;
        backoff_ms = next > backoff_max_ms ? backoff_max_ms : next;
      }
    }
    fprintf(stderr, "Grabbed scanner exclusively: %s\n", device_path);

    if (listen_mode && !notified_ready) {
      sd_notify_text("READY=1\n");
      notified_ready = 1;
    }

    int shift_down = 0;
    length = 0;
    buffer[0] = '\0';

    int lost_device = 0;
    while (!lost_device) {
      fd_set read_fds;
      struct timeval timeout;
      struct timeval *timeout_ptr = NULL;

      FD_ZERO(&read_fds);
      FD_SET(device_fd, &read_fds);
      int maxfd = device_fd;

      if (listen_mode) {
        FD_SET(listen_fd, &read_fds);
        if (listen_fd > maxfd) {
          maxfd = listen_fd;
        }
        if (client_fd >= 0) {
          FD_SET(client_fd, &read_fds);
          if (client_fd > maxfd) {
            maxfd = client_fd;
          }
        }
      }

      if (length > 0) {
        timeout.tv_sec = idle_ms / 1000;
        timeout.tv_usec = (idle_ms % 1000) * 1000;
        timeout_ptr = &timeout;
      }

      int ready = select(maxfd + 1, &read_fds, NULL, NULL, timeout_ptr);
      if (ready < 0) {
        if (errno == EINTR) {
          continue;
        }
        fprintf(stderr, "select failed: %s (reopening)\n", strerror(errno));
        lost_device = 1;
        break;
      }
      if (ready == 0) {
        submit(buffer, &length, listen_mode);
        continue;
      }

      if (listen_mode && FD_ISSET(listen_fd, &read_fds)) {
        int c = accept4(listen_fd, NULL, NULL, SOCK_CLOEXEC);
        if (c >= 0) {
          if (client_fd >= 0) {
            close(client_fd);
          }
          client_fd = c;
          fprintf(stderr, "scan-grab: client connected\n");
        }
      }

      if (listen_mode && client_fd >= 0 && FD_ISSET(client_fd, &read_fds)) {
        char drain[256];
        ssize_t n = read(client_fd, drain, sizeof(drain));
        if (n <= 0) {
          close(client_fd);
          client_fd = -1;
          fprintf(stderr, "scan-grab: client disconnected\n");
        }
      }

      if (FD_ISSET(device_fd, &read_fds)) {
        struct input_event event;
        ssize_t bytes = read(device_fd, &event, sizeof(event));
        if (bytes == 0) {
          fprintf(stderr, "device closed (reopening)\n");
          lost_device = 1;
          break;
        }
        if (bytes < 0) {
          if (errno == EINTR) {
            continue;
          }
          fprintf(stderr, "read failed: %s (reopening)\n", strerror(errno));
          lost_device = 1;
          break;
        }
        if ((size_t)bytes < sizeof(event)) {
          continue;
        }
        if (event.type != EV_KEY) {
          continue;
        }

        if (event.code == KEY_LEFTSHIFT || event.code == KEY_RIGHTSHIFT) {
          shift_down = event.value != 0;
          continue;
        }
        if (event.value != 1) {
          continue;
        }
        if (event.code == KEY_ENTER || event.code == KEY_KPENTER) {
          submit(buffer, &length, listen_mode);
          continue;
        }

        char ch = key_to_char(event.code, shift_down);
        if (ch && length + 1 < sizeof(buffer)) {
          buffer[length++] = ch;
          buffer[length] = '\0';
        }
      }
    }

    if (length > 0) {
      fprintf(stderr, "discarding partial buffer after disconnect\n");
      length = 0;
      buffer[0] = '\0';
    }
    close_release();
    fprintf(stderr, "scanner reconnecting in %d ms...\n", reconnect_ms);
    sleep_ms(reconnect_ms);
  }
}
