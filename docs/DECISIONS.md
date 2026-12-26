# Decisions

- Broken versions are whole copies of the module, not patch files: applying patches behaves
  differently inside another git repo, and the diff for display is easy to compute.
- The reference version of each module is the oracle for planted bugs.
- The model used for generation is kept in a local, uncommitted file until the owner decides
  whether to publish it.
- Phase tags are held until the owner has reviewed the specs.
