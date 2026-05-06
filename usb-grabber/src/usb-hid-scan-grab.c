#define _GNU_SOURCE
/*
 * Read a USB HID boot keyboard (barcode wedge) via libusb interrupt transfers.
 * Intended for devices hidden from evdev with usbhid.quirks=...:0x4 (HID_QUIRK_IGNORE).
 *
 * Same line protocol as scan-grab.c: decoded characters, one line per scan
 * (HID Return/Keypad Enter or idle timeout). Optional:
 *   --listen UNIX_SOCKET
 *
 * Default VID/PID: Hangzhou Worlde USBScn (see lsusb); override with --vid / --pid.
 */
#include <errno.h>
#include <getopt.h>
#include <inttypes.h>
#include <stddef.h>
#include <libusb-1.0/libusb.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#ifndef USB_HID_SCAN_EP
#define USB_HID_SCAN_EP 0x83U
#endif

static volatile sig_atomic_t g_stop;
static int client_fd = -1;
static const char *g_socket_path;

static void on_signal(int signum) {
  (void)signum;
  g_stop = 1;
}

static void cleanup_listen_socket(void) {
  if (g_socket_path) {
    unlink(g_socket_path);
  }
}

static void output_line(const char *line, int listen_mode) {
  if (!listen_mode) {
    fprintf(stdout, "%s\n", line);
    fflush(stdout);
    return;
  }
  if (client_fd < 0) {
    fprintf(stderr, "usb-hid-scan-grab: discarding line (no socket client)\n");
    return;
  }
  size_t len = strlen(line);
  char out[4098];
  if (len + 1 >= sizeof(out)) {
    fprintf(stderr, "usb-hid-scan-grab: line too long\n");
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
      fprintf(stderr, "usb-hid-scan-grab: write client: %s\n", strerror(errno));
      close(client_fd);
      client_fd = -1;
      return;
    }
    pos += (size_t)w;
  }
}

static void submit_buffer(char *buffer, size_t *length, int listen_mode) {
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

static int shift_from_modifiers(uint8_t mod) {
  return (mod & 0x22) != 0;
}

/* USB HID usage IDs (keyboard page), US layout — matches typical wedge scanners. */
static char hid_usage_to_char(uint8_t usage, int shift) {
  if (usage == 0) {
    return 0;
  }
  /* Letters a-z usages 0x04-0x1d */
  if (usage >= 0x04 && usage <= 0x1d) {
    char base = (char)('a' + (int)(usage - 0x04));
    return shift ? (char)(base - 'a' + 'A') : base;
  }
  /* Digits 1-0 usages 0x1e-0x27 */
  static const char digit[] = "1234567890";
  static const char sym[] = "!@#$%^&*()";
  if (usage >= 0x1e && usage <= 0x27) {
    int i = (int)(usage - 0x1e);
    return shift ? sym[i] : digit[i];
  }
  switch (usage) {
    case 0x28: /* Return / Enter */
      return '\n';
    case 0x58: /* Keypad Enter */
      return '\n';
    case 0x2c:
      return ' ';
    case 0x2d:
      return shift ? '_' : '-';
    case 0x2e:
      return shift ? '+' : '=';
    case 0x2f:
      return shift ? '{' : '[';
    case 0x30:
      return shift ? '}' : ']';
    case 0x31:
      return shift ? '|' : '\\';
    case 0x33:
      return shift ? ':' : ';';
    case 0x34:
      return shift ? '"' : '\'';
    case 0x35:
      return shift ? '~' : '`';
    case 0x36:
      return shift ? '<' : ',';
    case 0x37:
      return shift ? '>' : '.';
    case 0x38:
      return shift ? '?' : '/';
    default:
      return 0;
  }
}

/* USB HID class: SET_PROTOCOL — 0 = Boot, 1 = Report (HID 1.1). */
static void hid_set_boot_protocol(libusb_device_handle *dh, int iface) {
  int r = libusb_control_transfer(
      dh,
      LIBUSB_REQUEST_TYPE_CLASS | LIBUSB_RECIPIENT_INTERFACE,
      0x0b, /* SET_PROTOCOL */
      0,    /* Boot */
      (uint16_t)iface,
      NULL,
      0,
      2000);
  if (r < 0) {
    fprintf(stderr, "usb-hid-scan-grab: SET_PROTOCOL(boot) returned %s (continuing)\n", libusb_error_name(r));
  } else {
    fprintf(stderr, "usb-hid-scan-grab: SET_PROTOCOL(boot) ok\n");
  }
}

static void collect_new_keys_ex(const unsigned char *prev, const unsigned char *cur, int key_off, int n_slots, uint8_t *out,
                                int *outn) {
  int n = 0;
  for (int i = 0; i < n_slots; i++) {
    uint8_t k = cur[key_off + i];
    if (k == 0) {
      continue;
    }
    int was = 0;
    for (int j = 0; j < n_slots; j++) {
      if (prev[key_off + j] == k) {
        was = 1;
        break;
      }
    }
    if (!was && n < 7) {
      out[n++] = k;
    }
  }
  out[n] = 0;
  *outn = n;
}

/*
 * Report ID 0x01 + boot keyboard: [id][mod][0][keys…]. Reserved byte must be 0.
 * Plain boot: [mod][0][keys…] — first byte 0x01 is often Left Control, not an ID.
 */
static int layout_rid1(const unsigned char *r, int len) {
  return len >= 8 && r[0] == 0x01 && r[2] == 0;
}

static void sleep_ms(int ms) {
  if (ms < 1) {
    ms = 1;
  }
  usleep((useconds_t)ms * 1000);
}

static int setup_listen_unix(const char *path) {
  size_t plen = strlen(path);
  if (plen == 0 || plen >= sizeof(struct sockaddr_un) - offsetof(struct sockaddr_un, sun_path)) {
    fprintf(stderr, "usb-hid-scan-grab: socket path too long\n");
    return -1;
  }
  int srv = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
  if (srv < 0) {
    perror("socket");
    return -1;
  }
  struct sockaddr_un addr;
  memset(&addr, 0, sizeof(addr));
  addr.sun_family = AF_UNIX;
  memcpy(addr.sun_path, path, plen + 1);
  unlink(path);
  if (bind(srv, (struct sockaddr *)&addr, (socklen_t)(offsetof(struct sockaddr_un, sun_path) + plen + 1)) < 0) {
    perror("bind");
    close(srv);
    return -1;
  }
  if (chmod(path, 0666) != 0) {
    perror("chmod socket");
  }
  if (listen(srv, 4) < 0) {
    perror("listen");
    close(srv);
    unlink(path);
    return -1;
  }
  return srv;
}

static int parse_hex16(const char *s, uint16_t *out) {
  char *end = NULL;
  unsigned long v = strtoul(s, &end, 0);
  if (end == s || v > 0xffff) {
    return -1;
  }
  *out = (uint16_t)v;
  return 0;
}

static void usage_die(const char *argv0) {
  fprintf(stderr,
          "Usage: %s [--listen UNIX_SOCK] [--vid 0x218] [--pid 0x210] [--ep 0x83] [idle-ms]\n"
          "  idle-ms: partial buffer flush after quiet period (default 350)\n",
          argv0);
  exit(2);
}

int main(int argc, char **argv) {
  const char *listen_path = NULL;
  uint16_t vid = 0x0218;
  uint16_t pid = 0x0210;
  uint16_t ep_in = (uint16_t)USB_HID_SCAN_EP;
  int idle_ms = 350;
  int listen_mode = 0;
  int listen_fd = -1;

  static const struct option longopts[] = {
      {"listen", required_argument, NULL, 'l'},
      {"vid", required_argument, NULL, 'V'},
      {"pid", required_argument, NULL, 'P'},
      {"ep", required_argument, NULL, 'e'},
      {NULL, 0, NULL, 0},
  };
  int opt;
  while ((opt = getopt_long(argc, argv, "l:V:P:e:", longopts, NULL)) != -1) {
    switch (opt) {
      case 'l':
        listen_path = optarg;
        listen_mode = 1;
        g_socket_path = listen_path;
        break;
      case 'V':
        if (parse_hex16(optarg, &vid) < 0) {
          usage_die(argv[0]);
        }
        break;
      case 'P':
        if (parse_hex16(optarg, &pid) < 0) {
          usage_die(argv[0]);
        }
        break;
      case 'e':
        if (parse_hex16(optarg, &ep_in) < 0) {
          usage_die(argv[0]);
        }
        break;
      default:
        usage_die(argv[0]);
    }
  }
  if (optind < argc) {
    idle_ms = atoi(argv[optind]);
    if (idle_ms < 50) {
      idle_ms = 50;
    }
  }

  signal(SIGINT, on_signal);
  signal(SIGTERM, on_signal);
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
    fprintf(stderr, "usb-hid-scan-grab: listening on %s\n", listen_path);
  }

  char buffer[4096];
  size_t length = 0;
  struct timespec last_key_ts;
  clock_gettime(CLOCK_MONOTONIC, &last_key_ts);

  unsigned char prev_report[16];
  memset(prev_report, 0, sizeof(prev_report));

  while (!g_stop) {
    libusb_context *ctx = NULL;
    libusb_device_handle *dev = NULL;
    if (libusb_init(&ctx) != LIBUSB_SUCCESS) {
      fprintf(stderr, "libusb_init failed\n");
      sleep_ms(500);
      continue;
    }

    dev = libusb_open_device_with_vid_pid(ctx, vid, pid);
    if (!dev) {
      fprintf(stderr, "usb-hid-scan-grab: device %04x:%04x not found; retry in 1s\n", (unsigned)vid, (unsigned)pid);
      libusb_exit(ctx);
      sleep_ms(1000);
      continue;
    }

    libusb_set_auto_detach_kernel_driver(dev, 1);
    int r = libusb_claim_interface(dev, 0);
    if (r != LIBUSB_SUCCESS) {
      fprintf(stderr, "claim interface 0: %s\n", libusb_error_name(r));
      libusb_close(dev);
      libusb_exit(ctx);
      sleep_ms(1000);
      continue;
    }

    hid_set_boot_protocol(dev, 0);

    fprintf(stderr, "usb-hid-scan-grab: opened %04x:%04x ep_in=0x%02x\n", (unsigned)vid, (unsigned)pid,
            (unsigned)ep_in);

    memset(prev_report, 0, sizeof(prev_report));
    length = 0;
    buffer[0] = '\0';

    while (!g_stop) {
      struct pollfd pfd[2];
      int npfd = 0;
      if (listen_mode) {
        pfd[npfd].fd = listen_fd;
        pfd[npfd].events = POLLIN;
        npfd++;
        if (client_fd >= 0) {
          pfd[npfd].fd = client_fd;
          pfd[npfd].events = POLLIN;
          npfd++;
        }
      }
      int pret = 0;
      if (npfd > 0) {
        pret = poll(pfd, (unsigned int)npfd, 0);
      }
      if (pret > 0 && listen_mode) {
        for (int i = 0; i < npfd; i++) {
          if (!(pfd[i].revents & POLLIN)) {
            continue;
          }
          if (pfd[i].fd == listen_fd) {
            int c = accept4(listen_fd, NULL, NULL, SOCK_CLOEXEC);
            if (c >= 0) {
              if (client_fd >= 0) {
                close(client_fd);
              }
              client_fd = c;
              fprintf(stderr, "usb-hid-scan-grab: client connected\n");
            }
          } else if (pfd[i].fd == client_fd) {
            char drain[256];
            ssize_t n = read(client_fd, drain, sizeof(drain));
            if (n <= 0) {
              close(client_fd);
              client_fd = -1;
              fprintf(stderr, "usb-hid-scan-grab: client disconnected\n");
            }
          }
        }
      }

      unsigned char report[16];
      memset(report, 0, sizeof(report));
      int transferred = 0;
      int tr = libusb_interrupt_transfer(dev, (unsigned char)ep_in, report, (int)sizeof(report), &transferred, 100);
      struct timespec now;
      clock_gettime(CLOCK_MONOTONIC, &now);

      if (tr == LIBUSB_ERROR_NO_DEVICE || tr == LIBUSB_ERROR_IO) {
        fprintf(stderr, "usb-hid-scan-grab: device lost (%s)\n", libusb_error_name(tr));
        break;
      }

      if (length > 0) {
        int64_t ms = (now.tv_sec - last_key_ts.tv_sec) * 1000LL + (now.tv_nsec - last_key_ts.tv_nsec) / 1000000LL;
        if (ms >= idle_ms) {
          submit_buffer(buffer, &length, listen_mode);
        }
      }

      if (tr != LIBUSB_SUCCESS) {
        if (tr == LIBUSB_ERROR_TIMEOUT) {
          continue;
        }
        fprintf(stderr, "interrupt: %s\n", libusb_error_name(tr));
        sleep_ms(50);
        continue;
      }

      if (transferred < 2) {
        continue;
      }

      int rid = layout_rid1(report, transferred);
      int mod_off = rid ? 1 : 0;
      int key_off = rid ? 3 : 2;
      int n_slots = rid ? 5 : 6;
      if (key_off + n_slots > transferred) {
        n_slots = transferred - key_off;
        if (n_slots < 1) {
          continue;
        }
      }

      int shift = shift_from_modifiers(report[mod_off]);
      uint8_t newkeys[8];
      int nk = 0;
      collect_new_keys_ex(prev_report, report, key_off, n_slots, newkeys, &nk);

      /*
       * Many barcode wedges re-send the same boot report for repeated scancodes
       * without an all-keys-up frame between identical characters (e.g. "tt", "99").
       * collect_new_keys_ex then yields nk==0; treat identical report + single key
       * as an extra character.
       */
      if (nk == 0) {
        size_t cmplen = (size_t)transferred < 8 ? (size_t)transferred : 8;
        if (cmplen >= (size_t)(key_off + 1) && memcmp(prev_report, report, cmplen) == 0) {
          int nz = 0;
          uint8_t ku = 0;
          for (int i = 0; i < n_slots; i++) {
            uint8_t k = report[key_off + i];
            if (k != 0 && k != 0x28 && k != 0x58) {
              nz++;
              ku = k;
            }
          }
          if (nz == 1) {
            char ch = hid_usage_to_char(ku, shift);
            if (ch && ch != '\n' && length + 1 < sizeof(buffer)) {
              buffer[length++] = ch;
              buffer[length] = '\0';
              clock_gettime(CLOCK_MONOTONIC, &last_key_ts);
            }
          }
        }
      }

      for (int i = 0; i < nk; i++) {
        uint8_t u = newkeys[i];
        if (u == 0x28 || u == 0x58) {
          submit_buffer(buffer, &length, listen_mode);
          clock_gettime(CLOCK_MONOTONIC, &last_key_ts);
          continue;
        }
        char ch = hid_usage_to_char(u, shift);
        if (ch && ch != '\n' && length + 1 < sizeof(buffer)) {
          buffer[length++] = ch;
          buffer[length] = '\0';
          clock_gettime(CLOCK_MONOTONIC, &last_key_ts);
        }
      }

      memcpy(prev_report, report, sizeof(prev_report));
    }

    submit_buffer(buffer, &length, listen_mode);
    libusb_release_interface(dev, 0);
    libusb_close(dev);
    libusb_exit(ctx);
    fprintf(stderr, "usb-hid-scan-grab: reconnecting in 500ms...\n");
    sleep_ms(500);
  }

  if (listen_mode) {
    if (client_fd >= 0) {
      close(client_fd);
    }
    close(listen_fd);
    cleanup_listen_socket();
  }
  return 0;
}
