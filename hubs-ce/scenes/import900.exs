alias Ret.{Account, Hub, Repo, Scene, SceneListing, Storage}
dir = "/tmp/hubscenes900"
account = Account.account_for_email("ADMIN_EMAIL") || raise "account non trovato"

own = fn path, type ->
  key = SecureRandom.hex()
  {:ok, uuid} = Storage.store(path, type, key, nil)
  {:ok, file} = Storage.promote(uuid, key, nil, account, false)
  file
end

File.read!("#{dir}/manifest.tsv")
|> String.split("\n", trim: true)
|> Enum.with_index()
|> Enum.each(fn {line, order} ->
  [key, name, desc, size] = String.split(line, "\t")

  if Repo.get_by(Scene, name: name) do
    IO.puts("#{name}: esiste gia', salto")
  else
    model = own.("#{dir}/#{key}.glb", "model/gltf-binary")
    shot = own.("#{dir}/#{key}.jpg", "image/jpeg")
    project = own.("#{dir}/#{key}.spoke", "application/json")

    {:ok, scene} =
      %Scene{}
      |> Scene.changeset(account, model, shot, project, %{name: name, description: desc, allow_remixing: false, allow_promotion: true})
      |> Repo.insert()

    tags = if key == "generale", do: ["featured", "default"], else: ["featured"]

    {:ok, listing} =
      %SceneListing{}
      |> SceneListing.changeset_for_listing_for_scene(scene, %{tags: %{"tags" => tags}, order: order + 200})
      |> Repo.insert()

    {:ok, hub} = Hub.create_room(%{name: name, description: desc, scene_id: listing.scene_listing_sid, room_size: String.to_integer(size)}, account)
    IO.puts("#{name}: https://hubs.example.org/#{hub.hub_sid}/#{hub.slug}")
  end
end)
