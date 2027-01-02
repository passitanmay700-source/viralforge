import { Config } from "@remotion/cli/config";
// Software-GL rendering of the heavy three.js scene needs a long per-frame
// timeout (default 30 s is not enough on this machine).
Config.setTimeoutInMilliseconds(600000);
Config.setConcurrency(2);
Config.setChromiumOpenGlRenderer("angle");
