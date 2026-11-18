import flightsUrl from "../chart-data/flights.json?url";
import { calculate } from "./explore-data.js";
let flights;
self.onmessage = async ({ data: { id, filters } }) => {
  try {
    flights ??= fetch(flightsUrl)
      .then((response) => {
        if (!response.ok) throw new Error("Could not load test flights.");
        return response.json();
      })
      .catch((error) => {
        flights = undefined;
        throw error;
      });
    self.postMessage({ id, result: calculate(await flights, filters) });
  } catch (error) {
    self.postMessage({ id, error: error.message });
  }
};
