import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { deleteScan, rerunAI, startScan, getScan } from "./api";

function respond(status, body) {
  return Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
}

beforeEach(() => {
  window.localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(() => respond(200, {})));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const lastCall = () => fetch.mock.calls.at(-1);

describe("admin key", () => {
  it("is sent on delete and re-run when the owner has stored one", async () => {
    window.localStorage.setItem("adminKey", "s3cret");
    await deleteScan("abc");
    expect(lastCall()[1].headers).toEqual({ "X-API-Key": "s3cret" });
    await rerunAI("abc");
    expect(lastCall()[1].headers).toEqual({ "X-API-Key": "s3cret" });
  });

  it("is not sent when none is stored, and never on other requests", async () => {
    await deleteScan("abc");
    expect(lastCall()[1].headers).toEqual({});

    window.localStorage.setItem("adminKey", "s3cret");
    await getScan("abc");
    expect(lastCall()[1]).toBeUndefined();
    await startScan({ url: "http://a.test" });
    expect(lastCall()[1].headers).toEqual({ "Content-Type": "application/json" });
  });
});

describe("error messages", () => {
  it("uses the server's message", async () => {
    fetch.mockImplementationOnce(() => respond(429, { detail: "Too many scans from your address." }));
    await expect(startScan({ url: "http://a.test" })).rejects.toThrow("Too many scans from your address.");

    fetch.mockImplementationOnce(() => respond(401, { detail: "An admin API key is required for this action." }));
    await expect(deleteScan("abc")).rejects.toThrow("An admin API key is required");
  });

  it("joins validation messages", async () => {
    fetch.mockImplementationOnce(() => respond(422, { detail: [{ msg: "bad one" }, { msg: "bad two" }] }));
    await expect(startScan({})).rejects.toThrow("bad one, bad two");
  });

  it("explains an unreachable backend", async () => {
    fetch.mockImplementationOnce(() => Promise.reject(new TypeError("Failed to fetch")));
    await expect(getScan("abc")).rejects.toThrow("Cannot reach the backend");
  });
});
