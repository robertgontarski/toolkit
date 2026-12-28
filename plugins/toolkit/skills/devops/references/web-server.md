# nginx and Apache

## nginx as a proxy

- **The slash behind `proxy_pass` decides the path.** For `location /api/` and the request `/api/users`: `proxy_pass
  http://app;` sends `/api/users`, `proxy_pass http://app/;` sends `/users`. In a `location` with a pattern write it
  without a path. With a variable in it a path is not joined to the request, it replaces it.
- **`add_header` and `proxy_set_header` are inherited only while the block has none of its own.** One `add_header` in a
  `location` drops all security headers of the `server`. Repeat them there, or include them from one file.
  `add_header_inherit merge` does it from 1.29.3.
- `add_header` leaves out error pages unless `always` stands at the end.
- Defaults changed in 1.29.7: HTTP/1.1 and open connections to the application are on. Before that set
  `proxy_http_version 1.1`, `proxy_set_header Connection ""` and `keepalive` in `upstream`.
- `Host` is the name behind `proxy_pass` unless you set `proxy_set_header Host $host`. The application then builds wrong
  links and redirects.
- WebSockets need `Upgrade` and `Connection` passed on, and a longer `proxy_read_timeout`.

## The address of the client

- `$proxy_add_x_forwarded_for` **adds to what the client sent**, so everything on the left can be made up. The outermost
  proxy sets `X-Forwarded-For $remote_addr`.
- Behind a load balancer take the address with `set_real_ip_from <its network>`, `real_ip_header X-Forwarded-For` and
  `real_ip_recursive on`. **`set_real_ip_from 0.0.0.0/0` lets everybody choose their address**, and with it a limit or
  an allow-list means nothing.

## Limits and time

- `client_max_body_size` is 1 MB, then 413. Set it for the `location` with uploads, and equal to the limit of the
  application, such as `post_max_size` in PHP.
- `proxy_read_timeout`, 60 seconds, is the pause between two reads and not the whole answer. **Let the application give
  up before the proxy does**, otherwise it goes on working for a client that already has a 504.
- After an error or a timeout nginx asks the next server of an `upstream`, for `GET` too when it was slow and not dead.
  For `POST` it does not, and `non_idempotent` would make it: never for payments.
- Server-sent events and streams need `proxy_buffering off` in their `location`, or `X-Accel-Buffering: no` from the
  application.

## Names

- **A name in `proxy_pass` or `upstream` is looked up at the start only.** After the container behind it gets a new
  address, nginx still asks the old one, and it does not start while the name is unknown. From 1.27.3 write `server
  app:8080 resolve;` with a `zone` in `upstream`, and a `resolver` outside of `server`. Before that use a variable in
  `proxy_pass` with a `resolver`.
- A request with an unknown `Host` goes to the first `server` of the port. Have a `default_server` that refuses it.

## Files and PHP

- Before a script goes to PHP check that the file exists: `try_files $uri =404`. Never run PHP in the directory for
  uploads.
- When a deployment switches a symlink, pass `$realpath_root` instead of `$document_root`, or PHP keeps the old files.
- Deny dot files, `location ~ /\.(?!well-known/) { deny all; }`, also below a CDN.

```nginx
resolver 127.0.0.11 valid=10s;

upstream app {
    zone app 64k;
    server app:8080 resolve;
}

server {
    listen 8080 default_server;
    return 444;
}

server {
    listen 8080;
    server_name shop.example.com;

    add_header X-Content-Type-Options nosniff always;

    location / {
        proxy_pass http://app;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /upload/ {
        client_max_body_size 20m;
        proxy_pass http://app;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

`127.0.0.11` is the resolver inside a Docker network. Behind another proxy that ends TLS, `$scheme` is wrong: pass on
what that proxy says, if it is trusted.

## Apache

- `ProxyPass` and `ProxyPassReverse` have a slash at the end on both sides or on none. An exception, `ProxyPass /static
  !`, stands before the general one.
- `ProxyRequests` stays `Off`. A reverse proxy does not need it, and `On` opens the server as a proxy for everybody.
  `ProxyPreserveHost On` passes on the `Host`.
- For the address of the client use `mod_remoteip`: `RemoteIPHeader` **together with** `RemoteIPInternalProxy` or
  `RemoteIPTrustedProxy`. Without one of these it trusts everybody.
- `Header set` is missing on errors and on redirects that Apache makes itself: write `Header always set`. The two are
  separate lists, so the same header in both is sent twice.
- `AllowOverride None` is the default, and then a `.htaccess` does nothing without an error. Put the rules into the
  configuration of the site: `.htaccess` is read again for each request.
- **`<Location>` does not protect files**, because another address can lead to the same one. Use `<Directory>`. Without
  a rule for `/` access to all files is allowed, so there has to be `Require all denied`, which most packages bring
  along.
- `AllowEncodedSlashes` is off: an address with `%2F` gets 404 before the application sees it.
- The MPM `event` with PHP-FPM serves many open connections. Changing from `mod_php` to it is work of its own.

## TLS

nginx has only TLS 1.2 and 1.3 on by default from 1.27.3, so an own `ssl_protocols` is mostly old. `http2 on;` replaces
`listen ... http2` from 1.25.1. A redirect to HTTPS goes to a fixed name, not to `$host`, in the `default_server`. HSTS
with `includeSubDomains` cannot be taken back for as long as `max-age` runs: begin with a short time and ask first.

## Check

`nginx -t`, `apachectl configtest`, in a container with the version of the project. Both look at files and names of
certificates too, so a missing one is an error of the test and not of the file. Then ask it with `curl` for a path with
and without the slash, an error page with its headers, and a made-up `X-Forwarded-For`. The user reloads the live
server: `nginx -t && nginx -s reload`, or `apachectl graceful`. With a broken configuration nginx keeps running with the
old one, so a reload without the test looks like a success.
