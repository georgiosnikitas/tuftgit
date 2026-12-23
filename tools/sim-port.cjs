// Preload for running simulator/server.js on another port (default 4318) next to an
// existing :4317 instance. The server only accepts Host/Origin 127.0.0.1:4317, so
// requests are rewritten to that value before they reach its handler.
const http = require("node:http");

const port = Number(process.env.TUFTGIT_SIM_PORT || 4318);
const createServer = http.createServer;

http.createServer = function (handler) {
  const server = createServer.call(this, (req, res) => {
    req.headers.host = "127.0.0.1:4317";
    if (req.headers.origin) req.headers.origin = "http://127.0.0.1:4317";
    return handler(req, res);
  });
  const listen = server.listen;
  server.listen = function (_port, host, callback) {
    return listen.call(this, port, host, () => {
      console.log(`Tuftgit simulator (review copy): http://127.0.0.1:${port}`);
      if (callback) callback();
    });
  };
  return server;
};
