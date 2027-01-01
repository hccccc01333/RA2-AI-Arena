"""Arena/1 adapter for the vendored MIT release of codewar 1.0.0."""

from sdk import query, serve

from . import expedition, flank, massed, unfold, vanguard


class Codewar:
    def reset(self, game):
        home = tuple(game["home"])
        module = {
            "XNewHghts.MAP": vanguard,
            "XHailMary.MAP": massed,
            "XMP29U2.MAP": unfold if home == (52, 97) else flank,
            "BldFeud.MAP": expedition,
        }[game["map"]]
        self.policy = module.Policy(home, tuple(game["goal"]))

    def act(self, obs):
        def preview(name, x, y):
            return query("placement", type_name=name, x=x, y=y)

        return list(self.policy.decide(obs, query("build_options")["options"], preview))


if __name__ == "__main__":
    serve(Codewar())
