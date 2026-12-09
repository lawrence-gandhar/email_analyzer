// The lesson page editor: Editor.js with the Academy's own panel, resource and expand blocks.
document.addEventListener("DOMContentLoaded", () => {
  const root = document.querySelector(".ui-block-editor");
  if (!root || !window.EditorJS) return;

  const element = (tag, className, props = {}) => Object.assign(document.createElement(tag), { className, ...props });
  const icon = (text) => `<b>${text}</b>`;

  // A coloured panel. Each kind is its own block type: info, warning, success and error.
  const callout = (kind, title, mark) => class {
    static get toolbox() { return { title, icon: icon(mark) }; }
    static get sanitize() { return { text: { b: true, i: true, a: true, br: true, code: true, mark: true, u: true } }; }
    constructor({ data }) { this.data = data; }
    render() {
      const box = element("div", `ui-blocks__callout ui-blocks__callout--${kind}`);
      this.field = element("div", "ui-block-editor__text", { contentEditable: "true", innerHTML: this.data.text || "" });
      this.field.setAttribute("aria-label", `${title} text`);
      box.append(element("strong", "", { textContent: title }), this.field);
      return box;
    }
    save() { return { text: this.field.innerHTML }; }
  };

  class ResourceBlock {
    static get toolbox() { return { title: "Resource", icon: icon("R") }; }
    constructor({ data, config }) { this.data = data; this.resources = config.resources; }
    render() {
      this.select = element("select", "form-select mb-2");
      this.select.setAttribute("aria-label", "Resource");
      const empty = this.resources.length ? "Choose a resource" : "Add a resource on the Resources page first";
      this.select.append(new Option(empty, ""));
      this.resources.forEach((resource) => this.select.append(new Option(resource.title, resource.id)));
      this.select.value = this.data.resource_id || "";
      return this.select;
    }
    save() { return { resource_id: this.select.value }; }
  }

  class ExpandBlock {
    static get toolbox() { return { title: "Expand", icon: icon("&#9656;") }; }
    static get enableLineBreaks() { return true; }
    constructor({ data }) { this.data = data; }
    render() {
      const box = element("div", "ui-block-editor__expand");
      this.title = element("input", "form-control mb-2", { placeholder: "Section title", value: this.data.title || "" });
      this.text = element("textarea", "form-control", { placeholder: "Hidden until opened", rows: 3, value: this.data.text || "" });
      this.title.setAttribute("aria-label", "Section title");
      this.text.setAttribute("aria-label", "Section text");
      box.append(this.title, this.text);
      return box;
    }
    save() { return { title: this.title.value, text: this.text.value }; }
  }

  // A video: an uploaded file, or a YouTube or Vimeo link, which the server checks when the page is saved.
  let uploading = 0;

  class VideoBlock {
    static get toolbox() { return { title: "Video", icon: icon("&#9654;") }; }
    constructor({ data }) { this.data = { url: data.url || "", caption: data.caption || "" }; }
    render() {
      this.box = element("div", "ui-block-editor__video");
      this.draw();
      return this.box;
    }
    draw() {
      if (!this.data.url) return this.drawChoice();
      const shown = this.data.url.startsWith("/academy/videos/")
        ? element("video", "", { controls: true, preload: "metadata", src: this.data.url })
        : element("div", "ui-block-editor__link", { textContent: `Linked video: ${this.data.url}` });
      const caption = element("input", "form-control mb-2", { placeholder: "Caption (optional)", value: this.data.caption });
      caption.setAttribute("aria-label", "Video caption");
      caption.addEventListener("input", () => { this.data.caption = caption.value; });
      const change = element("button", "btn btn-sm btn-light", { type: "button", textContent: "Choose another video" });
      change.addEventListener("click", () => { this.data.url = ""; this.draw(); });
      this.box.replaceChildren(shown, caption, change);
    }
    drawChoice() {
      const file = element("input", "form-control", { type: "file", accept: "video/mp4,video/webm" });
      file.setAttribute("aria-label", `Upload a video of up to ${root.dataset.videoMb} MB`);
      const link = element("input", "form-control", { placeholder: "or paste a YouTube or Vimeo link and press Enter" });
      link.setAttribute("aria-label", "Video link");
      this.status = element("div", "ui-block-editor__status", { textContent: `MP4 or WebM, up to ${root.dataset.videoMb} MB.` });
      const use = () => {
        if (!link.value.trim()) return;
        this.data.url = link.value.trim();
        this.draw();
      };
      link.addEventListener("keydown", (event) => {
        if (event.key !== "Enter") return;
        event.preventDefault();
        event.stopPropagation();  // otherwise the editor starts a new block
        use();
      });
      link.addEventListener("change", use);
      file.addEventListener("change", () => { if (file.files[0]) this.upload(file); });
      this.box.replaceChildren(file, link, this.status);
    }
    upload(input) {
      const video = input.files[0];
      if (video.size > root.dataset.videoMb * 1024 * 1024) {
        this.status.textContent = `The video is larger than ${root.dataset.videoMb} MB.`;
        return;
      }
      const request = new XMLHttpRequest();  // fetch cannot report how much has been sent
      const body = new FormData();
      body.append("video", video);
      input.disabled = true;
      uploading += 1;
      request.upload.addEventListener("progress", (event) => {
        if (event.lengthComputable) this.status.textContent = `Uploading ${Math.round((100 * event.loaded) / event.total)}%`;
      });
      request.addEventListener("loadend", () => {
        uploading -= 1;
        input.disabled = false;
        let answer = {};
        try { answer = JSON.parse(request.responseText); } catch { /* not JSON: the message below is shown */ }
        if (request.status === 200 && answer.url) {
          this.data.url = answer.url;
          this.draw();
        } else {
          this.status.textContent = answer.error || answer.detail || "The video could not be uploaded.";
        }
      });
      request.open("POST", root.dataset.video);
      request.setRequestHeader("x-csrftoken", root.dataset.csrf);
      request.send(body);
    }
    save() { return { ...this.data }; }
  }

  const state = root.querySelector(".ui-block-editor__state");
  let dirty = false;
  let ready = false;

  const editor = new EditorJS({
    holder: root.querySelector(".ui-block-editor__holder"),
    data: JSON.parse(root.dataset.content),
    placeholder: "Write, or press / for blocks",
    tools: {
      header: { class: Header, inlineToolbar: true, config: { levels: [1, 2, 3], defaultLevel: 2 } },
      list: { class: EditorjsList, inlineToolbar: true },
      info: { class: callout("info", "Info", "i"), inlineToolbar: true },
      warning: { class: callout("warning", "Warning", "!"), inlineToolbar: true },
      success: { class: callout("success", "Success", "&#10003;"), inlineToolbar: true },
      error: { class: callout("error", "Error", "&#10005;"), inlineToolbar: true },
      image: { class: ImageTool, config: { endpoints: { byFile: root.dataset.upload }, field: "image",
        types: "image/png,image/jpeg,image/gif,image/webp", additionalRequestHeaders: { "x-csrftoken": root.dataset.csrf } } },
      video: VideoBlock,
      code: CodeTool,
      resource: { class: ResourceBlock, config: { resources: JSON.parse(root.dataset.resources) } },
      expand: ExpandBlock,
    },
    onReady: () => { ready = true; },
    onChange: () => {
      if (!ready) return;
      dirty = true;
      state.textContent = "Not saved yet";
    },
  });

  // "# ", "## " or "### " at the start of a line turns it into a heading.
  root.addEventListener("input", async (event) => {
    const line = event.target.closest(".ce-paragraph");
    const found = line && line.textContent.match(/^(#{1,3})[ \u00a0]/);
    if (!found) return;
    const index = editor.blocks.getCurrentBlockIndex();
    const text = line.innerHTML.replace(/^#{1,3}(&nbsp;| )/, "");
    editor.blocks.insert("header", { text, level: found[1].length }, {}, index, true, true);
    // Replacing the block loses the cursor, so put it in the heading before the next key is pressed.
    const heading = editor.blocks.getBlockByIndex(index).holder.querySelector(".ce-header");
    heading.focus();
    window.getSelection().selectAllChildren(heading);
    window.getSelection().collapseToEnd();
  });

  const save = async () => {
    if (uploading) {
      state.textContent = "Wait for the video to finish uploading.";
      return;
    }
    state.textContent = "Saving";
    try {
      const body = new FormData();
      body.append("content", JSON.stringify(await editor.save()));
      const reply = await fetch(root.dataset.save, { method: "POST", body, headers: { "x-csrftoken": root.dataset.csrf } });
      const answer = await reply.json();
      if (!reply.ok) throw new Error(answer.error || answer.detail);
      dirty = false;
      state.textContent = "Saved";
    } catch (error) {
      state.textContent = error.message || "The page could not be saved.";
    }
  };

  root.querySelector("[data-editor-save]").addEventListener("click", save);
  window.addEventListener("beforeunload", (event) => { if (dirty || uploading) event.preventDefault(); });
});
