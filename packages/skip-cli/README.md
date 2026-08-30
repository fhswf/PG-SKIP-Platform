# skip-cli

Command line tools for the Skip platform.

```sh
skip template validate <path>...   # validate template directories
skip template render <path>        # print cluster manifests (RGD + catalog CR)
```

`render` output is meant to be piped into `kubectl apply -f -`; the `templates`
target in the root Makefile does exactly that for every directory under
`templates/`.
